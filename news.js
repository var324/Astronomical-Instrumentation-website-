(() => {
  "use strict";
  const DATA_URL = "data/space_news.json";
  const REFRESH_MS = 5 * 60 * 1000;
  const esc = (value) => String(value ?? "");
  const dateLabel = (value) => {
    if (!value) return "Date not supplied";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "Date not supplied" :
      date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC";
  };
  const safeUrl = (value) => {
    try {
      const url = new URL(value, window.location.href);
      return ["https:", "http:"].includes(url.protocol) ? url.href : "";
    } catch { return ""; }
  };
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const articleCard = (article, compact = false) => {
    const card = make("article", "global-news-card" + (compact ? " compact" : ""));
    const possibleVideo = article.video || (String(article.image || "").includes("youtube.com/embed") ? article.image : "");
    const videoUrl = safeUrl(possibleVideo);
    if (videoUrl && /youtube\.com\/embed|youtube-nocookie\.com\/embed/.test(videoUrl)) {
      const video = document.createElement("iframe");
      video.className = "global-news-image";
      video.src = videoUrl;
      video.title = article.title || "Agency news video";
      video.loading = "lazy";
      video.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share";
      video.allowFullscreen = true;
      video.referrerPolicy = "strict-origin-when-cross-origin";
      card.append(video);
    } else if (article.image && safeUrl(article.image)) {
      const image = make("img", "global-news-image");
      image.src = safeUrl(article.image);
      image.alt = article.title || "Agency news image";
      image.loading = "lazy";
      card.append(image);
    }
    const body = make("div", "global-news-card-body");
    const meta = make("p", "global-news-meta",
      [article.agency, article.category, dateLabel(article.published_at)].filter(Boolean).join(" • "));
    const title = make("h3", "", article.title || "Untitled agency update");
    const summary = make("p", "global-news-summary", article.summary || article.description || "");
    body.append(meta, title, summary);
    const link = make("a", "global-news-link", "Read original report ↗");
    link.href = safeUrl(article.url) || "#";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    body.append(link);
    if (article.credit) body.append(make("p", "global-news-credit", "Image/source credit: " + article.credit));
    card.append(body);
    return card;
  };
  const countryLink = (country, agency) =>
    "country-news.html?country=" + encodeURIComponent(country) + "&agency=" + encodeURIComponent(agency);

  async function loadGlobalNews() {
    const root = document.getElementById("global-news-content");
    if (!root) return;
    try {
      const response = await fetch(DATA_URL + "?v=" + Date.now(), { cache: "no-store" });
      if (!response.ok) throw new Error("News data returned HTTP " + response.status);
      const data = await response.json();
      const updated = document.getElementById("global-news-updated");
      if (updated) updated.textContent = "Feed updated " + dateLabel(data.last_updated);
      root.replaceChildren();

      const hotSection = document.getElementById("hot-news-section");
      const hotList = document.getElementById("hot-news-list");
      const hot = Array.isArray(data.hot_news) ? data.hot_news : [];
      if (hotSection && hotList) {
        hotList.replaceChildren();
        hot.slice(0, 6).forEach(item => hotList.append(articleCard(item, true)));
        hotSection.hidden = hot.length === 0;
      }

      const continents = data.continents || {};
      let groupsFound = 0;
      Object.entries(continents).forEach(([continent, countries]) => {
        if (!countries || typeof countries !== "object") return;
        const section = make("section", "continent-news-block");
        section.append(make("h2", "continent-news-title", continent));
        const grid = make("div", "global-news-grid");
        Object.entries(countries).forEach(([countryName, agencyGroups]) => {
          (Array.isArray(agencyGroups) ? agencyGroups : []).forEach(countryGroup => {
            const country = countryGroup.country || countryName || "Unknown country";
            const agency = countryGroup.agency || "Space agency";
            const articles = (countryGroup.articles || []).slice()
              .sort((a, b) => new Date(b.published_at || 0) - new Date(a.published_at || 0));
            if (!articles.length) return;
            groupsFound++;
            const group = make("section", "agency-news-group");
            const heading = make("div", "agency-news-heading");
            const headingText = make("div", "");
            headingText.append(make("h3", "", country), make("p", "", agency));
            const more = make("a", "agency-more-link", "All " + articles.length + " updates ↗");
            more.href = countryLink(country, agency);
            heading.append(headingText, more);
            group.append(heading);
            const cards = make("div", "agency-news-cards");
            articles.slice(0, 2).forEach(item => cards.append(articleCard(item, true)));
            group.append(cards);
            grid.append(group);
          });
        });
        if (grid.childElementCount) {
          section.append(grid);
          root.append(section);
        }
      });
      if (!groupsFound) root.append(make("p", "global-news-loading", "No current articles are available from the configured official feeds."));
      if (data.feed_errors?.length) {
        const note = make("p", "global-news-feed-note",
          data.feed_errors.length + " agency feed(s) could not be reached during the latest update. Other feeds remain available.");
        root.append(note);
      }
    } catch (error) {
      root.replaceChildren(make("p", "global-news-error",
        "The latest news feed could not be loaded. Please try again later."));
      console.error("Global agency news:", error);
    }
  }

  async function loadCountryNews() {
    const root = document.getElementById("country-news-content");
    if (!root) return;
    const params = new URLSearchParams(window.location.search);
    const country = params.get("country") || "";
    const agency = params.get("agency") || "";
    const heading = document.getElementById("country-news-heading");
    if (heading) heading.textContent = agency ? country + " — " + agency : country + " Space News";
    try {
      const response = await fetch(DATA_URL + "?v=" + Date.now(), { cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      const found = [];
      Object.values(data.continents || {}).forEach(countryMap => {
        if (!countryMap || typeof countryMap !== "object") return;
        Object.values(countryMap).flat().forEach(group => {
          if (group.country === country && (!agency || group.agency === agency)) {
            (group.articles || []).forEach(article => found.push(article));
          }
        });
      });
      found.sort((a, b) => new Date(b.published_at || 0) - new Date(a.published_at || 0));
      root.replaceChildren();
      if (!found.length) {
        root.append(make("p", "global-news-loading", "No articles are currently available for this agency."));
      } else {
        found.forEach(article => root.append(articleCard(article)));
      }
      const updated = document.getElementById("country-news-updated");
      if (updated) updated.textContent = "Feed updated " + dateLabel(data.last_updated);
    } catch (error) {
      root.replaceChildren(make("p", "global-news-error", "Unable to load this agency's news right now."));
      console.error("Country agency news:", error);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    loadGlobalNews();
    loadCountryNews();
    window.setInterval(loadGlobalNews, REFRESH_MS);
    window.setInterval(loadCountryNews, REFRESH_MS);
  });
})();