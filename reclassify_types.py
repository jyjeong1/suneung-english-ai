#!/usr/bin/env python3
"""영어 앱 전체 문제 단원 재분류 (Opus)
- _type이 없는 문제: type 필드 + 지문 검토 후 _type 설정
- _type이 있는 문제: 지문 내용과 맞는지 재검토 후 필요시 수정
사용법: python3 reclassify_types.py
"""
import json, os, sys, time, threading
import urllib.request, ssl
from concurrent.futures import ThreadPoolExecutor, as_completed

API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
API_URL = "https://api.anthropic.com/v1/messages"
MODEL = "claude-opus-4-6"
MAX_WORKERS = 3  # Opus rate limit 고려
QUESTIONS_FILE = "questions.js"
PROGRESS_FILE = "reclassify_progress.json"

VALID_TYPES = [
    '글의 목적', '심경 추론', '필자의 주장', '요지/주제', '제목 추론',
    '어법 판단', '어휘 적절성', '빈칸 추론', '무관한 문장', '글의 순서',
    '문장 삽입', '요약문 완성'
]

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
lock = threading.Lock()
done_count = 0
fail_count = 0


def call_api(prompt, retries=3):
    body = json.dumps({
        "model": MODEL,
        "max_tokens": 100,
        "messages": [{"role": "user", "content": prompt}]
    }).encode()
    req = urllib.request.Request(API_URL, data=body, method='POST')
    req.add_header('x-api-key', API_KEY)
    req.add_header('anthropic-version', '2023-06-01')
    req.add_header('content-type', 'application/json')
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=60) as resp:
                data = json.loads(resp.read().decode())
                return data['content'][0]['text'].strip()
        except Exception as e:
            if attempt < retries - 1:
                time.sleep((attempt + 1) * 5)
            else:
                raise


def build_prompt(q):
    passage = q.get('passage', '')[:600]
    current_type = q.get('type', '') or q.get('_type', '')
    choices_sample = ''
    if q.get('choices'):
        choices_sample = '\n'.join(q['choices'][:2])

    return f"""다음 수능 영어 문제의 지문과 선택지를 보고, 올바른 문제 유형을 아래 목록에서 하나만 골라 정확히 그대로 출력하세요.

유형 목록:
글의 목적 / 심경 추론 / 필자의 주장 / 요지/주제 / 제목 추론 / 어법 판단 / 어휘 적절성 / 빈칸 추론 / 무관한 문장 / 글의 순서 / 문장 삽입 / 요약문 완성

현재 분류: {current_type}

[지문]
{passage}

[선택지 샘플]
{choices_sample}

유형만 출력 (다른 텍스트 없이):"""


def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            return json.load(f)
    return {}


def save_progress(progress):
    with lock:
        with open(PROGRESS_FILE, 'w') as f:
            json.dump(progress, f, ensure_ascii=False, indent=2)


def process(args):
    global done_count, fail_count
    idx, total, q, progress = args
    qid = q['_qid']

    try:
        result = call_api(build_prompt(q))
        # 유효한 유형인지 확인
        matched = next((t for t in VALID_TYPES if t in result), None)
        if matched:
            with lock:
                progress[qid] = matched
                done_count += 1
                n = done_count
            changed = matched != (q.get('_type') or q.get('type', ''))
            mark = '🔄' if changed else '✅'
            print(f"  {mark} [{n}/{total}] {qid} | {q.get('type','')} → {matched}")
            return qid, matched
        else:
            with lock:
                fail_count += 1
            print(f"  ❌ {qid} | 인식 불가: {result[:30]}")
            return qid, None
    except Exception as e:
        with lock:
            fail_count += 1
        print(f"  ❌ {qid} | {e}")
        return qid, None


def main():
    with open(QUESTIONS_FILE, 'r') as f:
        c = f.read()
    questions = json.loads(c[c.find('['):c.rfind(']')+1])
    progress = load_progress()

    remaining = [q for q in questions if q['_qid'] not in progress]
    done = len(questions) - len(remaining)
    total = len(questions)

    print(f"🎯 전체 {total}문제 재분류")
    print(f"   완료: {done} | 남은: {len(remaining)}")
    print(f"   모델: {MODEL} | 병렬: {MAX_WORKERS}개\n")

    if not remaining:
        print("✅ 모두 완료! questions.js에 반영합니다.")
        apply_and_save(questions, progress)
        return

    args_list = [(i, total, q, progress) for i, q in enumerate(remaining)]
    start = time.time()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(process, args) for args in args_list]
        for i, future in enumerate(as_completed(futures)):
            future.result()
            if (i + 1) % 50 == 0:
                save_progress(progress)
                elapsed = time.time() - start
                rate = (i + 1) / elapsed * 60
                print(f"  💾 중간 저장 | {i+1}/{len(remaining)} | {rate:.0f}/분")
        time.sleep(1)

    save_progress(progress)
    elapsed = time.time() - start
    print(f"\n📊 성공: {done_count} | 실패: {fail_count} | 소요: {elapsed/60:.1f}분")
    apply_and_save(questions, progress)


def apply_and_save(questions, progress):
    changed = 0
    for q in questions:
        qid = q['_qid']
        if qid in progress and progress[qid]:
            new_type = progress[qid]
            if q.get('_type') != new_type or q.get('type') != new_type:
                changed += 1
            q['_type'] = new_type
            q['type'] = new_type
    js = 'const QUESTION_BANK = ' + json.dumps(questions, ensure_ascii=False, indent=2) + ';\n'
    with open(QUESTIONS_FILE, 'w') as f:
        f.write(js)
    print(f"✅ questions.js 업데이트: {changed}문제 유형 수정")


if __name__ == '__main__':
    main()
