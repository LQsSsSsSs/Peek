// 在临时 HTML 中运行真实应用，替换所有后端请求。
const items = Array.from({length: 30}, (_, i) => ({
  id: i+1, title: i ? "工具 " + i : "Peek 专题", tags: [], category: "tool",
  source: {name:"本机"}, published_at:"2026-01-01T00:00:00Z", heat: 70,
  url:"https://example.invalid/", summary:"示例", starred:false
}));
let digestQuery;
window.fetch = async (url, options) => {
  const params = new URL(url, "http://localhost").searchParams;
  if (url === "/api/bootstrap") return Response.json({settings:{default_window:"72h"}, stats:{starred_items:0}});
  if (url.startsWith("/api/digest?")) {
    digestQuery = params.get("q");
    return Response.json({window:"72h", category:"all", markdown:"摘要",count:1});
  }
  if (url === "/api/items/1/star") return Response.json({item:{...items[0], ...JSON.parse(options.body)}});
  if (url.startsWith("/api/items?")) return Response.json({items,total:30,facets:{total:30},window:"72h"});
  throw Error(url);
};
(async () => {
  const assert = (ok, msg) => { if (!ok) throw Error(msg); };
  const click = action => document.querySelector('[data-action="'+action+'"]:not(:disabled)').click();
  const input = document.querySelector("#searchInput");
  const samples = [];
  await initApp();
  click("page");
  assert(document.querySelectorAll("article").length === 6, "翻页");
  function query(text) {
    input.value = text;
    input.dispatchEvent(new Event("input"));
  }
  for (let i=0;i<30;i++) {
    query("");
    const start = performance.now();
    query("专题");
    assert(document.querySelectorAll("article").length === 1, "搜索");
    samples.push(performance.now()-start);
  }
  const p95 = samples.sort((a,b)=>a-b)[28];
  assert(p95 < 50, "搜索超时 "+p95);
  click("open-digest");
  await new Promise(resolve => setTimeout(resolve, 30));
  assert(digestQuery === "专题" && document.querySelector("#digestText"), "简报");
  click("close-digest");
  click("detail");
  assert(document.querySelector("#detailTitle").textContent === "Peek 专题", "详情");
  click("toggle-star");
  await new Promise(resolve => setTimeout(resolve, 30));
  assert(document.querySelector("#navStarCount").textContent === "1", "收藏");
  click("close-drawer");
  assert(document.documentElement.scrollWidth <= innerWidth, "横向溢出");
  document.documentElement.dataset.ms = p95.toFixed(2);
  document.documentElement.dataset.result = "PASS";
})().catch(e => document.documentElement.dataset.result = String(e));
