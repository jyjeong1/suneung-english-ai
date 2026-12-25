const functions = require("firebase-functions");
const admin = require("firebase-admin");
const fetch = require("node-fetch");

admin.initializeApp();

exports.kakaoLogin = functions.https.onRequest(async (req, res) => {
  // CORS
  res.set("Access-Control-Allow-Origin", "*");
  res.set("Access-Control-Allow-Methods", "POST, OPTIONS");
  res.set("Access-Control-Allow-Headers", "Content-Type");
  if (req.method === "OPTIONS") { res.status(204).send(""); return; }

  if (req.method !== "POST") {
    res.status(405).json({error: "Method not allowed"});
    return;
  }

  const {accessToken} = req.body;
  if (!accessToken) {
    res.status(400).json({error: "accessToken is required"});
    return;
  }

  try {
    // 1. 카카오 API로 사용자 정보 조회
    const kakaoRes = await fetch("https://kapi.kakao.com/v2/user/me", {
      headers: {Authorization: `Bearer ${accessToken}`},
    });

    if (!kakaoRes.ok) {
      res.status(401).json({error: "Invalid Kakao access token"});
      return;
    }

    const kakaoUser = await kakaoRes.json();
    const kakaoId = String(kakaoUser.id);
    const nickname = kakaoUser.kakao_account?.profile?.nickname || "학생";
    const email = kakaoUser.kakao_account?.email || null;

    // 2. Firebase uid = kakao:{kakaoId}
    const uid = `kakao:${kakaoId}`;

    // 3. Firebase 사용자 생성 또는 업데이트
    try {
      await admin.auth().updateUser(uid, {displayName: nickname});
    } catch (e) {
      if (e.code === "auth/user-not-found") {
        const createData = {uid, displayName: nickname};
        if (email) createData.email = email;
        await admin.auth().createUser(createData);
      } else {
        throw e;
      }
    }

    // 4. Firebase Custom Token 발급
    const customToken = await admin.auth().createCustomToken(uid);

    res.status(200).json({customToken, displayName: nickname});
  } catch (error) {
    console.error("Kakao login error:", error);
    res.status(500).json({error: "Internal server error"});
  }
});
