// Amazon Cognito User Pools, called directly over HTTPS (no SDK needed).
// Sign-up sends a verification code by email; sign-in returns JWTs.
// The ID token is sent as "Authorization: Bearer <token>" to API Gateway,
// whose JWT authorizer validates signature, issuer, audience and expiry.
const cfg = window.SMART_SWAP_CONFIG;
const KEY = "smartswap.session";

async function cognito(target, body) {
  const res = await fetch(`https://cognito-idp.${cfg.region}.amazonaws.com/`, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-amz-json-1.1",
      "X-Amz-Target": `AWSCognitoIdentityProviderService.${target}`,
    },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(friendly(data.__type, data.message));
    err.code = (data.__type || "").split("#").pop();
    throw err;
  }
  return data;
}

function friendly(type = "", message = "") {
  const code = type.split("#").pop();
  return (
    {
      UserNotConfirmedException: "Confirm your email first: enter the code we sent you.",
      NotAuthorizedException: "Email or password is incorrect.",
      UsernameExistsException: "An account with this email already exists. Sign in instead.",
      CodeMismatchException: "That code is not right. Check the latest email from Smart Swap.",
      ExpiredCodeException: "That code has expired. Send a new one.",
      InvalidPasswordException: "Use at least 8 characters with an uppercase letter, a lowercase letter and a number.",
      LimitExceededException: "Too many attempts. Wait a few minutes and try again.",
    }[code] || message || "Something went wrong with sign-in."
  );
}

function decode(jwt) {
  const part = jwt.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  return JSON.parse(decodeURIComponent(escape(atob(part))));
}

function save(result, previous = {}) {
  const session = {
    idToken: result.IdToken,
    accessToken: result.AccessToken,
    refreshToken: result.RefreshToken || previous.refreshToken,
    expiresAt: Date.now() + (result.ExpiresIn || 3600) * 1000 - 60_000,
  };
  session.email = decode(session.idToken).email;
  localStorage.setItem(KEY, JSON.stringify(session));
  return session;
}

export const auth = {
  demo: !!cfg.demo,
  current() {
    if (cfg.demo) return JSON.parse(localStorage.getItem(KEY + ".demo") || "null");
    return JSON.parse(localStorage.getItem(KEY) || "null");
  },
  async signUp(email, password, username) {
    if (cfg.demo) { localStorage.setItem("smartswap.demo.username", username); return; }
    // preferred_username travels in the ID token; the backend claims it in the
    // usernames table (unique) on the first sign-in
    await cognito("SignUp", {
      ClientId: cfg.clientId, Username: email, Password: password,
      UserAttributes: [{ Name: "email", Value: email }, { Name: "preferred_username", Value: username }],
    });
  },
  async confirm(email, code) {
    if (cfg.demo) return;
    await cognito("ConfirmSignUp", { ClientId: cfg.clientId, Username: email, ConfirmationCode: code.trim() });
  },
  async resend(email) {
    if (cfg.demo) return;
    await cognito("ResendConfirmationCode", { ClientId: cfg.clientId, Username: email });
  },
  async signIn(email, password) {
    if (cfg.demo) {
      const s = { email, demo: true };
      localStorage.setItem(KEY + ".demo", JSON.stringify(s));
      return s;
    }
    const data = await cognito("InitiateAuth", {
      ClientId: cfg.clientId,
      AuthFlow: "USER_PASSWORD_AUTH",
      AuthParameters: { USERNAME: email, PASSWORD: password },
    });
    return save(data.AuthenticationResult);
  },
  async token() {
    const s = this.current();
    if (!s) return null;
    if (cfg.demo) return "demo";
    if (Date.now() < s.expiresAt) return s.idToken;
    try {
      const data = await cognito("InitiateAuth", {
        ClientId: cfg.clientId,
        AuthFlow: "REFRESH_TOKEN_AUTH",
        AuthParameters: { REFRESH_TOKEN: s.refreshToken },
      });
      return save(data.AuthenticationResult, s).idToken;
    } catch {
      this.signOut();
      return null;
    }
  },
  signOut() {
    const s = this.current();
    if (s && s.refreshToken && !cfg.demo) {
      cognito("RevokeToken", { ClientId: cfg.clientId, Token: s.refreshToken }).catch(() => {});
    }
    localStorage.removeItem(cfg.demo ? KEY + ".demo" : KEY);
  },
};
