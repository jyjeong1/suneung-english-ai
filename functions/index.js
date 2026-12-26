const functions = require("firebase-functions");
const admin = require("firebase-admin");
const fetch = require("node-fetch");

admin.initializeApp();

const KAKAO_REST_KEY = "9629f8cf43092d6e0c8d135f01ffc29a";
const KAKAO_CLIENT_SECRET = "CIL2Cg8NfXK48CjbrIcND3iRsQqf4xHs";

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

  const {code, redirectUri} = req.body;
  if (!code || !redirectUri) {
    res.status(400).json({error: "code and redirectUri are required"});
    return;
  }

  try {
    // 1. 인가코드로 access_token 발급
    const tokenRes = await fetch("https://kauth.kakao.com/oauth/token", {
      method: "POST",
      headers: {"Content-Type": "application/x-www-form-urlencoded"},
      body: "grant_type=authorization_code"
        + "&client_id=" + KAKAO_REST_KEY
        + "&redirect_uri=" + encodeURIComponent(redirectUri)
        + "&code=" + code
        + "&client_secret=" + KAKAO_CLIENT_SECRET,
    });
    const tokenData = await tokenRes.json();
    console.log("Kakao token response:", JSON.stringify(tokenData));
    console.log("Request params:", {code: code.substring(0,10)+"...", redirectUri});
    if (!tokenData.access_token) {
      res.status(401).json({error: "Kakao token exchange failed", detail: tokenData});
      return;
    }

    // 2. 카카오 API로 사용자 정보 조회
    const kakaoRes = await fetch("https://kapi.kakao.com/v2/user/me", {
      headers: {Authorization: `Bearer ${tokenData.access_token}`},
    });

    if (!kakaoRes.ok) {
      res.status(401).json({error: "Invalid Kakao access token"});
      return;
    }

    const kakaoUser = await kakaoRes.json();
    const kakaoId = String(kakaoUser.id);
    const nickname = kakaoUser.kakao_account?.profile?.nickname || "학생";
    const email = kakaoUser.kakao_account?.email || null;

    // 3. Firebase uid = kakao:{kakaoId}
    const uid = `kakao:${kakaoId}`;

    // 4. Firebase 사용자 생성 또는 업데이트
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

    // 5. Firebase Custom Token 발급
    const customToken = await admin.auth().createCustomToken(uid);

    res.status(200).json({customToken, displayName: nickname});
  } catch (error) {
    console.error("Kakao login error:", error);
    res.status(500).json({error: "Internal server error"});
  }
});
