# Phase 7 public chatbot integration

The public API does not use the organization administrator's JWT token. It uses a short-lived, opaque session token created for each visitor.

## Public chatbot URL

After publishing a chatbot, the dashboard displays a Vercel page URL and a Railway widget/API URL:

```text
https://YOUR_VERCEL_DOMAIN/chat/PUBLIC_CHATBOT_ID
```

The Vercel rewrite serves the public chat page at this path, including on refresh. The page fetches public chatbot metadata and session APIs from the Railway backend. The public page requires no login.

## Website widget

Add the allowed domain in the dashboard, then place this code on that website:

```html
<script
  src="https://YOUR_RAILWAY_DOMAIN/static/widget.js"
  data-chatbot-id="PUBLIC_CHATBOT_ID"
  async>
</script>
```

The widget uses Shadow DOM, stores only the public session token in `sessionStorage`, and never receives Groq keys or database credentials.

## Public API

The implemented endpoints are:

| Purpose | Method | Endpoint |
|---|---|---|
| Read public chatbot metadata | `GET` | `/api/public/chatbots/{public_chatbot_id}` |
| Create visitor session | `POST` | `/api/public/chatbots/{public_chatbot_id}/sessions` |
| Send message | `POST` | `/api/public/sessions/{session_token}/messages` |
| Read history | `GET` | `/api/public/sessions/{session_token}/messages` |
| End session | `DELETE` | `/api/public/sessions/{session_token}` |

Create a session:

```http
POST /api/public/chatbots/PUBLIC_CHATBOT_ID/sessions
Content-Type: application/json

{"channel":"api"}
```

Response:

```json
{
  "session_token": "opaque-session-token",
  "expires_at": "2026-12-16T12:00:00",
  "chatbot": {
    "public_chatbot_id": "PUBLIC_CHATBOT_ID",
    "name": "Clinic Assistant",
    "welcome_message": "Hello! How can I help?"
  }
}
```

Send a message:

```http
POST /api/public/sessions/opaque-session-token/messages
Content-Type: application/json

{"message":"What are your opening hours?"}
```

Response:

```json
{
  "reply": "We are open from 9 AM to 5 PM.",
  "sources": [
    {
      "source_name": "clinic-hours.txt",
      "source_type": "txt",
      "page_number": 1
    }
  ]
}
```

Use HTTPS in production. Store mobile session tokens in secure storage and never place server credentials in a client application.

## Plain JavaScript

```javascript
const API = "https://YOUR_RAILWAY_DOMAIN/api/public";
const chatbotId = "PUBLIC_CHATBOT_ID";

const sessionResponse = await fetch(
  `${API}/chatbots/${encodeURIComponent(chatbotId)}/sessions`,
  {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel: "api" })
  }
);

if (!sessionResponse.ok) throw new Error("Could not create chat session");
const session = await sessionResponse.json();

const messageResponse = await fetch(
  `${API}/sessions/${encodeURIComponent(session.session_token)}/messages`,
  {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: "What are your opening hours?" })
  }
);

const result = await messageResponse.json();
console.log(result.reply);
console.log(result.sources);
```

## React

```jsx
import { useState } from "react";

const API = "https://YOUR_RAILWAY_DOMAIN/api/public";

export function Chatbot({ chatbotId }) {
  const [token, setToken] = useState("");
  const [reply, setReply] = useState("");

  async function start() {
    const response = await fetch(`${API}/chatbots/${chatbotId}/sessions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel: "api" })
    });
    const session = await response.json();
    setToken(session.session_token);
  }

  async function send(message) {
    const response = await fetch(`${API}/sessions/${token}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message })
    });
    const result = await response.json();
    setReply(result.reply);
  }

  return (
    <div>
      <button onClick={start}>Start chat</button>
      <button disabled={!token} onClick={() => send("What are your opening hours?")}>
        Ask
      </button>
      <p>{reply}</p>
    </div>
  );
}
```

## Android

```kotlin
val api = "https://YOUR_RAILWAY_DOMAIN/api/public"
val client = OkHttpClient()
val json = MediaType.get("application/json; charset=utf-8")

val sessionBody = RequestBody.create(json, """{"channel":"api"}""")
val sessionRequest = Request.Builder()
    .url("$api/chatbots/PUBLIC_CHATBOT_ID/sessions")
    .post(sessionBody)
    .build()

val sessionJson = client.newCall(sessionRequest).execute().use {
    require(it.isSuccessful)
    it.body()!!.string()
}
// Parse session_token securely, then use it in the message request.
```

The Android app should store the token in EncryptedSharedPreferences or another secure credential store. It must not embed server API keys.

## iOS

```swift
let api = URL(string: "https://YOUR_RAILWAY_DOMAIN/api/public")!
var request = URLRequest(url: api.appendingPathComponent("chatbots/PUBLIC_CHATBOT_ID/sessions"))
request.httpMethod = "POST"
request.setValue("application/json", forHTTPHeaderField: "Content-Type")
request.httpBody = Data(#"{"channel":"api"}"#.utf8)

let (data, response) = try await URLSession.shared.data(for: request)
guard (response as? HTTPURLResponse)?.statusCode == 201 else {
    throw URLError(.badServerResponse)
}
// Decode session_token securely, then call /sessions/{token}/messages.
```

Store the token in the iOS Keychain. Do not embed server credentials in the application.
