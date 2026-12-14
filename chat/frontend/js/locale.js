// Language for the chat interface. Conversation content and source results stay as provided.
const PREFERENCE_KEY = "nthu-chatbot-language";
const RESUME_CHAT_KEY = "nthu-chatbot-language-chat";
const copy = {
  page_title: ["清華校園情報員", "NTHU Campus Assistant"],
  skip_input: ["跳到輸入問題", "Skip to question input"],
  open_conversations: ["開啟對話列表", "Open conversations"],
  new_chat: ["新對話", "New chat"],
  conversations: ["對話列表", "Conversations"],
  my_chats: ["我的對話", "My conversations"],
  close_conversations: ["關閉對話列表", "Close conversations"],
  chat_limit: ["最多保留 50 則對話；新增對話時，最久未更新的對話會被自動刪除。", "Keeps up to 50 conversations. When you start a new one, the least recently updated conversation is deleted."],
  appearance: ["外觀", "Appearance"],
  theme_system: ["跟隨系統", "System theme"],
  theme_light: ["淺色", "Light theme"],
  theme_dark: ["深色", "Dark theme"],
  privacy_data: ["隱私權與資料", "Privacy and data"],
  my_profile: ["我的資料（稱呼、系所、記住的事）", "My profile and saved memories"],
  policy: ["隱私權政策", "Privacy policy"],
  delete_data: ["刪除我的所有資料", "Delete all my data"],
  entry_hint: ["登入後可保存對話和個人偏好，也可以先以訪客身分試用。", "Sign in to keep your conversations and preferences, or try the assistant as a guest."],
  member_login: ["使用 NTHUSA ID 登入", "Sign in with NTHUSA ID"],
  login: ["登入", "Sign in"],
  guest_try: ["訪客體驗 · 可提問 5 次", "Try as a guest · 5 messages"],
  guest_count: ["訪客 · 剩餘 {remaining} 次", "Guest · {remaining} left"],
  guest_name: ["訪客體驗", "Guest chat"],
  guest_continue: ["登入繼續", "Sign in"],
  guest_quota: ["已用完 5 次體驗，登入後繼續", "All 5 messages used. Sign in to continue."],
  guest_unavailable: ["今日訪客名額已滿，請登入。", "No guest trials left today. Please sign in."],
  guest_busy: ["上一則訊息處理中，請稍後重新整理。", "A reply is in progress. Reload in a moment."],
  guest_records: ["訪客對話保留 24 小時，登入後不會併入帳號。每次重試也會計入額度。", "Guest chats expire after 24 hours and stay separate from your account. Retries count toward the limit."],
  guest_retention: ["，只有持有本分頁試用憑證的人可以開啟這段對話。", ". This tab holds the temporary key to your chat."],
  logout: ["登出", "Log out"],
  loading_chat: ["載入對話中", "Loading conversation"],
  empty_chat: ["汪！想查什麼？ฅ'ω'ฅ", "What would you like to look up?"],
  chip_bus: ["往南大的公車", "Shuttle to Nanda"],
  chip_dining: ["現在開的餐廳", "Restaurants open now"],
  chip_library: ["總圖討論室", "Library study rooms"],
  chip_courses: ["找課程", "Find courses"],
  q_bus: ["下一班往南大的公車幾點？", "When is the next shuttle to Nanda Campus?"],
  q_dining: ["現在有哪些餐廳開著？", "Which campus restaurants are open now?"],
  q_library: ["總圖現在還有討論室嗎？", "Are there any study rooms available at the Main Library?"],
  q_courses: ["幫我找資工系的機器學習課程", "Find machine learning courses in the Department of Computer Science."],
  jump_latest: ["回到最新訊息", "Jump to latest message"],
  latest: ["最新", "Latest"],
  ai_notice: ["AI 的回覆可能會出錯，若有任何疑問歡迎聯繫開發者", "AI can make mistakes. Contact the developers if you have questions."],
  question_label: ["輸入問題", "Enter a question"],
  question_hint: ["輸入問題…", "Enter a question…"],
  send: ["送出", "Send"],
  connecting: ["連線中…", "Connecting…"],
  retry: ["重試", "Retry"],
  consent_title: ["開始前，請先看看本汪怎麼處理你的資料", "Before you start, see how we handle your data"],
  consent_openai_lead: ["你的提問會送到 ", "Your questions are sent to "],
  consent_openai_name: ["OpenAI（美國）", "OpenAI (United States)"],
  consent_openai_end: ["產生回答，並查詢清大校園資料服務。", " to generate answers. We also query NTHU’s campus data services."],
  consent_cloud_lead: ["對話紀錄存在 ", "Conversations are stored in "],
  consent_cloud_name: ["Google Cloud（東京）", "Google Cloud (Tokyo)"],
  consent_cloud_end: ["，其他使用者看不到；只有維運的學生會成員在除錯或處理申訴必要時才會存取，且會留下紀錄。每人最多保留 50 則對話。", ". Other users cannot see them. Student Association maintainers access them only when needed for debugging or handling complaints, and access is logged. Each user can keep up to 50 conversations."],
  consent_records: ["我們保存登入識別碼、LINE 綁定、顯示名稱、頭像與使用紀錄。稱呼、系所和記憶由你選擇是否提供。", "We store your sign-in identifier, LINE link, display name, picture and usage records. Your preferred name, department and saved memories are optional."],
  consent_deletion: ["你可以隨時在側欄刪除你的所有資料。", "You can delete all your data from the sidebar at any time."],
  read_policy: ["閱讀完整隱私權政策", "Read the full privacy policy"],
  policy_stale: ["隱私權政策剛更新，請稍後重新開啟頁面再同意。", "The privacy policy has changed. Reopen this page to review and accept it."],
  accept: ["我已閱讀並同意", "I have read and agree"],
  consent_skip: ["不同意的話，仍可以在 LINE 聊天室使用 @ 指令（例如 @公車）。", "If you don’t agree, you can still use @ commands in LINE, such as @transport."],
  profile: ["我的資料", "My profile"],
  profile_intro: ["想讓本汪怎麼稱呼你？讀哪個系？填了之後本汪查課程、公告會更貼心；不想說也可以直接略過。", "What should I call you? Which department are you in? These details help me find relevant courses and notices. You can skip this step."],
  nickname: ["稱呼", "Preferred name"],
  nickname_hint: ["例如：小明", "e.g. Alex"],
  department: ["系所", "Department"],
  department_hint: ["例如：資訊工程學系", "Choose from the list"],
  memories: ["本汪記住的事", "Saved memories"],
  memories_empty: ["還沒有。聊天時說「記得我住清齋」，本汪就會記下來。", "No memories yet. You can say “Remember that I live in Ching Hall” in a chat."],
  skip: ["略過", "Skip"],
  close: ["關閉", "Close"],
  save: ["儲存", "Save"],
  confirm_delete_chat: ["確定要刪除這個對話嗎？", "Delete this conversation?"],
  cancel: ["取消", "Cancel"],
  delete: ["刪除", "Delete"],
  theme_storage_error: ["瀏覽器無法儲存外觀設定，這次仍會套用。", "Your browser couldn’t save the theme. It still applies to this visit."],
  language: ["語言", "Language"],
  generic_error: ["發生錯誤：{detail}", "Something went wrong: {detail}"],
  connect_error: ["無法連線：{detail}", "Unable to connect: {detail}"],
  try_again: ["請稍後再試。", "Please try again."],
  data_deleted: ["你的資料已全部刪除。按「重試」會重新登入，以新使用者身分開始。", "All your data has been deleted. Tap Retry to sign in as a new user."],
  line_user: ["LINE 使用者", "LINE user"],
  user: ["使用者", "User"],
  responding: ["回覆中", "Responding"],
  responding_status: ["回覆中…", "Responding…"],
  loading_chat_status: ["載入對話中…", "Loading conversation…"],
  delete_chat: ["刪除對話", "Delete conversation"],
  consent_required: ["請先同意隱私權政策，再重新送出一次。", "Accept the privacy policy, then send your message again."],
  login_expired: ["登入已過期，重新登入中…", "Your session has expired. Signing in again…"],
  too_fast: ["訊息傳得有點快，等幾秒再試一次。", "You’re sending messages too quickly. Try again in a few seconds."],
  daily_quota: ["今日對話額度已用完，明天再來吧。", "You’ve reached today’s message limit. Come back tomorrow."],
  delete_memory: ["刪除「{value}」", "Delete “{value}”"],
  confirm_delete_data: ["將永久刪除你的所有對話、設定與使用紀錄，無法復原。確定要刪除嗎？", "Permanently delete all your conversations, settings and usage records? This action cannot be undone."],
  delete_forever: ["永久刪除", "Delete permanently"],
  deleting: ["刪除中…", "Deleting…"],
  deletion_incomplete: ["刪除沒有完成，請再試一次。", "Deletion couldn’t finish. Please try again."],
  deletion_logout: ["你的資料已全部刪除，正在登出…", "All your data has been deleted. Signing out…"],
  auth_config: ["登入服務尚未設定，請稍後再試。", "Sign-in is unavailable. Please try again later."],
  auth_failed: ["登入驗證失敗，請稍後再試。", "Couldn’t verify your sign-in. Please try again."],
  config_failed: ["無法載入連線設定。", "Couldn’t load connection settings."],
  invalid_input: ["輸入格式有誤", "Check the input and try again."],
  copy: ["複製", "Copy"],
  copy_reply: ["複製這則回覆", "Copy this reply"],
  copied: ["已複製", "Copied"],
  copy_failed: ["無法複製", "Couldn’t copy"],
  forgotten: ["🗑 已忘記：{items}", "🗑 Forgot: {items}"],
  remembered: ["📝 已記住：{items}（可在側欄「我的資料」修改）", "📝 Saved: {items}. You can edit these in My profile."],
  tool_running: ["正在使用", "In use"],
  tool_ok: ["已使用", "Used"],
  tool_err: ["呼叫失敗", "Tool failed"],
  tool_args: ["參數", "Parameters"],
  tool_result: ["結果", "Result"],
  thinking: ["思考中", "Thinking"],
  progress: ["過程", "Progress"],
  thought: ["已思考", "Finished thinking"],
  account_deleting: ["你的資料正在刪除，請完成刪除流程。", "Data deletion is in progress. Please finish deleting your data."],
  account_deleted: ["你的資料已刪除，請稍後再登入。", "Your data has been deleted. Try signing in again later."],
  department_ambiguous: ["請選擇正確的系所", "Choose your department from the suggestions."],
  department_not_found: ["找不到這個系所，請從清單選擇", "Department not found. Choose one from the list."],
  retry_stale: ["對話已經更新，請重新載入。", "This conversation has changed. Reload it and try again."],
  chat_timeout: ["回應逾時，請再試一次。", "The reply timed out. Please try again."],
  service_error: ["系統暫時無法回應，請稍後再試。", "The service is temporarily unavailable. Try again shortly."],
  campus_data_error: ["校園資料服務暫時無法連線，本汪晚點再幫你查，請稍後再試。", "Campus data is temporarily unavailable. Try again shortly."],
  tool_limit: ["工具呼叫次數過多，請把問題拆小一點再試。", "Too many tools were needed. Try asking a smaller question."],
  model_limit: ["這次請求超過模型的額度或大小限制，請縮小問題範圍，或稍等一分鐘再試。", "This request reached a model limit. Try a shorter question or wait a minute."],
  model_config: ["模型設定有誤（金鑰或模型名稱），請聯絡管理員。", "The model is misconfigured. Please contact the administrator."],
  model_unavailable: ["模型服務暫時無法回應，請稍後再試。", "The model is temporarily unavailable. Try again shortly."],
  model_error: ["模型回覆時發生錯誤，請稍後再試。", "The model couldn’t finish its reply. Please try again."],
  not_found: ["找不到資料。", "The requested item was not found."],
};

const attributes = {
  aria: "aria-label", title: "title", placeholder: "placeholder", question: "data-q",
};

export function samePath(value, origin = location.origin) {
  try {
    const url = new URL(value || "/", origin);
    return url.origin === origin && !url.pathname.startsWith("//") ? url.pathname + url.search : "/";
  } catch (_) {
    return "/";
  }
}

export function entryPath(url) {
  const nested = url.searchParams.get("liff.state");
  if (!nested) return url.pathname + url.search;
  const safe = new URL(samePath(nested, url.origin), url.origin);
  const lang = url.searchParams.get("lang");
  if (lang === "en" || lang === "zh") safe.searchParams.set("lang", lang);
  for (const key of ["q", "s"]) {
    if (!safe.searchParams.has(key) && url.searchParams.has(key)) {
      safe.searchParams.set(key, url.searchParams.get(key));
    }
  }
  return safe.pathname + safe.search;
}

export function getLocale(url = new URL(location.href), storage,
  languages = globalThis.navigator?.languages ?? [globalThis.navigator?.language]) {
  const explicit = new URL(entryPath(url), url.origin).searchParams.get("lang");
  if (explicit === "en" || explicit === "zh") return explicit;
  try {
    const saved = (storage ?? globalThis.localStorage)?.getItem(PREFERENCE_KEY);
    if (saved === "en" || saved === "zh") return saved;
  } catch (_) { /* Storage can be disabled inside an embedded browser. */ }
  for (const language of languages) {
    const base = language?.split("-")[0].toLowerCase();
    if (base === "en" || base === "zh") return base;
  }
  return "zh";
}

let locale = "zh";
export const language = () => locale;

export function t(key, values = {}) {
  return copy[key][locale === "en" ? 1 : 0].replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
}

export function errorText(error, fallback = "try_again") {
  if (error.dailyQuota) return t("daily_quota");
  if (error.code === "deletion_incomplete") return t(error.code);
  if (error.code && Object.hasOwn(copy, error.code)) {
    return locale === "zh" && error.message ? error.message : t(error.code);
  }
  if (locale === "zh" && error.message) return error.message;
  const status = { 404: "not_found", 422: "invalid_input", 429: "too_fast" }[error.status];
  return t(status || fallback);
}

export function applyLocale() {
  locale = getLocale();
  document.documentElement.lang = locale === "en" ? "en" : "zh-Hant";
  document.title = t("page_title");
  for (const element of document.querySelectorAll("[data-i18n]")) {
    element.textContent = t(element.dataset.i18n);
  }
  for (const [key, attr] of Object.entries(attributes)) {
    const selector = "data-i18n-" + key;
    for (const element of document.querySelectorAll("[" + selector + "]")) {
      element.setAttribute(attr, t(element.getAttribute(selector)));
    }
  }
  for (const link of document.querySelectorAll("[data-policy-link]")) {
    link.href = locale === "en" ? "./privacy-en.html" : "./privacy.html";
  }
  const select = document.getElementById("languageSelect");
  if (select) select.value = locale;
}

export function changeLanguage(value, sessionId) {
  if (value !== "zh" && value !== "en") return;
  try { localStorage.setItem(PREFERENCE_KEY, value); } catch (_) { /* URL still carries it. */ }
  const url = new URL(location.href);
  url.searchParams.set("lang", value);
  try {
    if (sessionId) sessionStorage.setItem(RESUME_CHAT_KEY, sessionId);
  } catch (_) { /* The latest conversation is opened if this storage is blocked. */ }
  location.replace(url.href);
}


export function takeLanguageChat() {
  try {
    const sessionId = sessionStorage.getItem(RESUME_CHAT_KEY);
    sessionStorage.removeItem(RESUME_CHAT_KEY);
    return sessionId;
  } catch (_) {
    return null;
  }
}
