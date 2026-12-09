// 美股觀測站：Cloudflare Worker 定時觸發器
//
// GitHub 的定時排程在系統忙碌時可能延遲或整段沒觸發，這個 Worker 由 Cloudflare 的 Cron Triggers
// 準時呼叫 GitHub API，啟動「整點快報」流程（等同在 Actions 頁面按 Run workflow）。
// GitHub 自己的排程照常保留當備援；同一個整點已經做好時，流程會自動略過，不會重複花費。
//
// 需要的設定（Cloudflare 的 Worker → Settings）：
//   Variables and Secrets：GITHUB_TOKEN（類型選 Secret）＝ GitHub 細粒度金鑰，
//                          只開放 usstock24/usstock24 這個存放庫的 Actions 讀寫權限。
//   Trigger events → Cron Triggers：35 * * * * 與 50 * * * *（分鐘數 UTC 與台灣時間相同）。
//
// 開啟 Worker 網址只會顯示狀態文字，不會觸發流程，避免被別人拿來亂觸發。

const REPO = "usstock24/usstock24";
const WORKFLOW = "hourly-report.yml";

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(trigger(env, event.cron));
  },

  async fetch() {
    return new Response("美股觀測站排程觸發器運作中（每小時 35、50 分啟動整點快報）。", {
      headers: { "content-type": "text/plain; charset=utf-8" },
    });
  },
};

async function trigger(env, cron) {
  const response = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "usstock24-trigger",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  if (!response.ok) {
    // 錯誤會出現在 Cloudflare 的 Worker → Logs，方便查原因（例如金鑰過期是 401）。
    throw new Error(`GitHub 回應 ${response.status}：${await response.text()}`);
  }
  console.log(`已觸發整點快報（${cron}）`);
}
