// Inline markup an in-page message may carry (a <code> name, a list of errors). Everything else -
// images, scripts, event handlers, forms - is dropped by DOMPurify before the text is inserted,
// because these messages echo template ids, config names and other values a user typed.
const INLINE_ALLOWED_TAGS = [
  "b",
  "br",
  "code",
  "em",
  "i",
  "li",
  "p",
  "span",
  "strong",
  "ul",
];

function setInlineHtml(element, html) {
  if (typeof DOMPurify === "undefined") {
    element.textContent = html;
    return;
  }
  element.innerHTML = DOMPurify.sanitize(html, {
    ALLOWED_TAGS: INLINE_ALLOWED_TAGS,
    ALLOWED_ATTR: ["class"],
  });
}

function throttle(func, limit, ...throttleArgs) {
  let inThrottle;
  return function (...args) {
    const context = this;
    if (!inThrottle) {
      func.apply(context, [...throttleArgs, ...args]);
      inThrottle = true;
      setTimeout(() => (inThrottle = false), limit);
    }
  };
}

// Dates in the browser's locale and time zone, with the time by default ("14 Mar 2025,
// 02:02:28" in en-GB), so every locale reads its own order. Input that is not a date comes back as is.
function bwFormatDateTime(
  value,
  options = { dateStyle: "medium", timeStyle: "medium" },
) {
  if (!value) return "";
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime())
    ? String(value)
    : date.toLocaleString(undefined, options);
}

// A short confirmation ("Copied", "Ban added") in the flash corner: icon, one line of text,
// a close button, gone after `delay` ms (0 keeps it). The message is text, never markup.
function bwToast(message, { severity = "success", delay = 4000 } = {}) {
  const container = document.getElementById("feedback-toast-container");
  if (!container || typeof bootstrap === "undefined") return null;
  const toast = document.createElement("div");
  toast.className = `bs-toast toast fade bw-toast-simple sev-${severity}`;
  toast.setAttribute("role", severity === "success" ? "status" : "alert");
  toast.setAttribute("aria-live", "polite");
  toast.setAttribute("aria-atomic", "true");
  const body = document.createElement("p");
  body.className = "bw-toast-msg";
  const icon = document.createElement("i");
  icon.className = `bx ${severity === "success" ? "bx-check-circle" : "bx-error-circle"}`;
  icon.setAttribute("aria-hidden", "true");
  const text = document.createElement("span");
  text.textContent = message;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "btn-close";
  close.setAttribute("data-bs-dismiss", "toast");
  close.setAttribute("aria-label", t("aria.label.close"));
  body.append(icon, text);
  toast.append(body, close);
  container.append(toast);
  toast.addEventListener("hidden.bs.toast", () => toast.remove());
  bootstrap.Toast.getOrCreateInstance(toast, {
    autohide: delay > 0,
    delay,
  }).show();
  return toast;
}
window.bwToast = bwToast;

class News {
  constructor(t) {
    this.BASE_URL = "https://www.bunkerweb.io/";
    this.t = t;
  }

  init() {
    const lastRefetch = sessionStorage.getItem("lastRefetch");
    const nowStamp = Math.round(Date.now() / 1000);

    if (lastRefetch && nowStamp > lastRefetch) {
      sessionStorage.removeItem("lastRefetch");
      sessionStorage.removeItem("lastNews");
    }

    const lastNews = sessionStorage.getItem("lastNews");

    if (lastNews && lastNews !== "undefined") {
      this.render(JSON.parse(lastNews));
    } else {
      $.getJSON(
        "https://www.bunkerweb.io/wp-json/wp/v2/posts?_embed&per_page=4&orderby=date&order=desc",
      )
        .done((res) => {
          const reverseData = res.reverse();
          this.render(reverseData);
        })
        .fail((e) => {
          console.error("Failed to fetch news:", e);
        });
    }
  }

  // The feed is remote: a textarea's own innerHTML decodes entities and never builds elements, while
  // jQuery's .html() hands a string holding <style, <script or <link to its HTML parser.
  decode(html) {
    const area = document.createElement("textarea");
    area.innerHTML = html;
    return area.value;
  }

  render(lastNews) {
    if (
      !sessionStorage.getItem("lastNews") &&
      !sessionStorage.getItem("lastRefetch")
    ) {
      sessionStorage.setItem(
        "lastRefetch",
        Math.round(Date.now() / 1000) + 3600,
      );
      sessionStorage.setItem("lastNews", JSON.stringify(lastNews));

      const newsNumber = lastNews.length;
      $("#news-pill").append(
        DOMPurify.sanitize(
          `<span class="badge rounded-pill badge-center-sm bg-danger ms-1_5">${newsNumber}</span>`,
        ),
      );
      $("#news-button").after(
        DOMPurify.sanitize(
          `<span class="badge-dot-text position-absolute top-0 start-100 translate-middle badge rounded-pill bg-danger">${newsNumber}<span class="visually-hidden" data-i18n="badge.unread_news">${this.t(
            "badge.unread_news",
          )}</span></span>`,
        ),
      );
    }

    const newsContainer = $("#data-news-container").empty();
    const homeNewsContainer = $("#data-news-container-home");
    if (homeNewsContainer) {
      homeNewsContainer.empty();
    }

    const orderedNews = [...lastNews].reverse();
    const lastItem = orderedNews[orderedNews.length - 1];

    // The data-news-row(-home) attribute lives on each card so any number of
    // cards can be dropped into whatever Bootstrap grid the caller uses.
    const newsRow = $("<div>", {
      class: "row g-6 justify-content-center",
    }).appendTo(newsContainer);

    orderedNews.forEach((news) => {
      const isLast = news === lastItem;

      const filteredTitle = news.title.rendered
        .trim()
        .replace(/^<p>([\s\S]*?)<\/p>$/i, "$1");
      const decodedTitle = this.decode(filteredTitle);

      const filteredExcerpt = news.excerpt.rendered
        .trim()
        .replace(/^<p>([\s\S]*?)<\/p>$/i, "$1");
      const decodedExcerpt = this.decode(filteredExcerpt);

      const articleTags = this.extractTerms(news);
      const formattedDate = this.formatDate(news.date);
      const featuredMedia = news._embedded?.["wp:featuredmedia"]?.[0] ?? null;
      const featuredImg = featuredMedia?.source_url ?? null;
      const featuredAlt =
        featuredMedia?.alt_text ||
        featuredMedia?.title?.rendered ||
        this.t("news.image_alt");

      // Render for sidebar/news page
      const cardElement = this.template(
        decodedTitle,
        news.link,
        featuredImg,
        featuredAlt,
        decodedExcerpt,
        articleTags,
        formattedDate,
        isLast,
        false,
      );
      newsRow.append(cardElement);
    });

    // Home dashboard renders the same posts as a sliding carousel (kit .news-*),
    // not a stacked list, so build it separately from the shared card template.
    if (homeNewsContainer.length) {
      this.renderHomeCarousel(orderedNews);
    }
  }

  // Build the home-page news carousel: one .news-slide per post (real blog
  // thumbnail + title + excerpt + tag), then wire dots / prev-next / autoplay.
  renderHomeCarousel(orderedNews) {
    const track = $("#data-news-container-home");
    if (!track.length) return;
    track.empty();

    orderedNews.forEach((news) => {
      const filteredTitle = news.title.rendered
        .trim()
        .replace(/^<p>([\s\S]*?)<\/p>$/i, "$1");
      const title = this.decode(filteredTitle);
      const filteredExcerpt = news.excerpt.rendered
        .trim()
        .replace(/^<p>([\s\S]*?)<\/p>$/i, "$1");
      const excerpt = this.decode(filteredExcerpt);
      const href = `${news.link}?utm_campaign=self&utm_source=ui`;
      const media = news._embedded?.["wp:featuredmedia"]?.[0] ?? null;
      const img = media?.source_url ?? null;
      const imgAlt =
        media?.alt_text || media?.title?.rendered || this.t("news.image_alt");
      const date = this.formatDate(news.date);
      const tags = this.extractTerms(news).filter(
        (tag) => tag?.slug && tag?.name,
      );
      const tagName = tags.length ? tags[0].name : "";

      const thumb = $("<div>", { class: "news-thumb" });
      if (img) {
        thumb.append(
          $("<img>", { src: img, alt: imgAlt || "", loading: "lazy" }),
        );
      }
      const content = $("<div>", { class: "news-content" }).append(
        $("<a>", {
          class: "news-title",
          href,
          target: "_blank",
          rel: "noopener",
          text: title,
        }),
        $("<p>", { class: "news-body", text: excerpt }),
      );
      const foot = $("<div>", { class: "news-foot" });
      if (date) foot.append($("<span>", { class: "news-date", text: date }));
      if (tagName) {
        foot.append(
          $("<span>", { class: "news-tag news-tag-primary" }).append(
            $("<i>", { class: "bx bx-purchase-tag", "aria-hidden": "true" }),
            document.createTextNode(tagName),
          ),
        );
      }
      content.append(foot);
      track.append($("<div>", { class: "news-slide" }).append(thumb, content));
    });

    this.initHomeCarousel();
  }

  initHomeCarousel() {
    const track = document.getElementById("data-news-container-home");
    const dotsWrap = document.getElementById("home-news-dots");
    if (!track || !dotsWrap) return;
    const slides = Array.from(track.querySelectorAll(".news-slide"));
    if (!slides.length) return;

    let idx = 0;
    let timer = null;

    const go = (n) => {
      idx = (n + slides.length) % slides.length;
      track.style.transform = `translateX(-${idx * 100}%)`;
      dots.forEach((dot, i) => dot.classList.toggle("active", i === idx));
    };
    const start = () => {
      if (slides.length > 1) timer = setInterval(() => go(idx + 1), 6000);
    };
    const restart = () => {
      clearInterval(timer);
      start();
    };

    dotsWrap.textContent = "";
    const dots = slides.map((_, i) => {
      const dot = document.createElement("button");
      dot.type = "button";
      dot.className = "news-dot" + (i === 0 ? " active" : "");
      dot.setAttribute(
        "aria-label",
        `${this.t("news.slide", "Slide")} ${i + 1}`,
      );
      dot.addEventListener("click", () => {
        go(i);
        restart();
      });
      dotsWrap.appendChild(dot);
      return dot;
    });

    const prev = document.getElementById("home-news-prev");
    const next = document.getElementById("home-news-next");
    if (prev)
      prev.addEventListener("click", () => {
        go(idx - 1);
        restart();
      });
    if (next)
      next.addEventListener("click", () => {
        go(idx + 1);
        restart();
      });

    const root = track.closest(".news-carousel");
    if (root) {
      root.addEventListener("mouseenter", () => clearInterval(timer));
      root.addEventListener("mouseleave", restart);
    }
    start();
  }

  // This markup is built client-side because the content comes from the news
  // API after the page has rendered.
  template(title, link, img, imgAlt, excerpt, tags, date, last, isHome) {
    const href = `${link}?utm_campaign=self&utm_source=ui`;
    const wrapper = $("<div>").attr(
      isHome ? "data-news-row-home" : "data-news-row",
      "",
    );
    const cardClasses = isHome || !last ? "card mb-1" : "card";
    const card = $("<div>", { class: cardClasses });
    const imageSrc = img ?? null;

    const validTags = tags.filter((tag) => tag?.slug && tag?.name);
    const tagLinks = validTags.map((tag) => ({
      name: tag.name,
      href: `${this.BASE_URL}category/${tag.slug}?utm_campaign=self&utm_source=ui`,
    }));

    // Same "Posted on: <date>" line for both variants -- translatable prefix
    // (news.posted_on) + caller-formatted date, matching the macro.
    const buildDateParagraph = () =>
      $("<p>", { class: "card-text mb-0" }).append(
        $("<small>", { class: "text-muted courier-prime" }).append(
          $("<span>", { "data-i18n": "news.posted_on" }).text(
            this.t("news.posted_on"),
          ),
          document.createTextNode(`: ${date}`),
        ),
      );

    // Same tag pills for both variants -- <i aria-hidden> icon, plain link (no
    // role="button"/aria-pressed -- these are category links, not toggles).
    const buildTagsParagraph = (btnClass, iconClass) =>
      $("<p>", { class: "d-flex flex-wrap m-0 gap-1" }).append(
        tagLinks.map((tag) =>
          $("<a>", {
            href: tag.href,
            class: btnClass,
            target: "_blank",
            rel: "noopener",
          }).append(
            $("<i>", { class: iconClass, "aria-hidden": "true" }),
            document.createTextNode(tag.name),
          ),
        ),
      );

    // Same footer for both variants (date left, tags right) -- the macro
    // deliberately unifies what used to be two divergent layouts.
    const buildFooter = (btnClass, iconClass) => {
      if (!date && !tagLinks.length) return null;
      const footer = $("<div>", {
        class:
          "card-footer p-0 mt-3 d-flex justify-content-between align-items-center flex-wrap gap-2",
      });
      if (date) footer.append(buildDateParagraph());
      if (tagLinks.length)
        footer.append(buildTagsParagraph(btnClass, iconClass));
      return footer;
    };

    if (isHome) {
      // Home page layout with image on the left
      const row = $("<div>", {
        class: "row g-0 align-items-center",
      });

      if (imageSrc) {
        const imgCol = $("<div>", { class: "col-md-5" }).appendTo(row);
        const imgLink = $("<a>", {
          class: "w-100",
          href,
          target: "_blank",
          rel: "noopener",
        }).append(
          $("<img>", {
            class: "card-img card-img-left",
            src: imageSrc,
            alt: imgAlt || "",
            loading: "lazy",
          }),
        );
        imgCol.append(imgLink);
      }

      const contentColClass = imageSrc ? "col-md-7" : "col-12";
      const contentCol = $("<div>", { class: contentColClass }).appendTo(row);
      const cardBody = $("<div>", { class: "card-body p-3" }).appendTo(
        contentCol,
      );

      const cardTitle = $("<h6>", { class: "card-title lh-sm mb-2" }).append(
        $("<a>", { href, target: "_blank", rel: "noopener", text: title }),
      );

      const cardText = $("<p>", {
        class: "card-text lh-1 courier-prime mb-0",
      }).append($("<small>", { text: excerpt }));

      cardBody.append(cardTitle, cardText);

      const footer = buildFooter(
        "btn btn-xs btn-outline-primary",
        "tf-icons bx bx-xs bx-purchase-tag me-1",
      );
      if (footer) cardBody.append(footer);

      card.append(row);
    } else {
      // Sidebar/news page layout with image on top
      if (imageSrc) {
        const imgLink = $("<a>", {
          href,
          target: "_blank",
          rel: "noopener",
        }).append(
          $("<img>", {
            class: "card-img-top",
            src: imageSrc,
            alt: imgAlt || "",
            loading: "lazy",
          }),
        );
        card.append(imgLink);
      }

      const cardBody = $("<div>", { class: "card-body" });
      const cardTitle = $("<h5>", { class: "card-title" }).append(
        $("<a>", { href, target: "_blank", rel: "noopener", text: title }),
      );
      const cardText = $("<p>", {
        class: "card-text courier-prime",
        text: excerpt,
      });

      cardBody.append(cardTitle, cardText);

      const footer = buildFooter(
        "btn btn-sm btn-outline-primary",
        "tf-icons bx bx-xs bx-purchase-tag bx-18px me-2",
      );
      if (footer) cardBody.append(footer);

      card.append(cardBody);
    }

    wrapper.append(card);
    return wrapper;
  }

  extractTerms(news) {
    const embeddedTerms = news._embedded?.["wp:term"] ?? [];
    const termMap = new Map();

    embeddedTerms
      .flat()
      .filter(
        (term) =>
          term &&
          (term.taxonomy === "category" || term.taxonomy === "post_tag") &&
          term.slug &&
          term.name,
      )
      .forEach((term) => {
        if (!termMap.has(term.slug)) {
          termMap.set(term.slug, { slug: term.slug, name: term.name });
        }
      });

    return Array.from(termMap.values());
  }

  formatDate(dateString) {
    // A post carries a day, not a time of day: same medium date style, no clock.
    return bwFormatDateTime(dateString, { dateStyle: "medium" });
  }
}

// Initialize the News class
$(document).ready(() => {
  // Ensure i18next is loaded before using it
  const t = typeof i18next !== "undefined" ? i18next.t : (key) => key; // Fallback

  // Define news items array
  let newsItemsKeys = [
    "banner.pro",
    "banner.support",
    "banner.community", // Example keys
  ];
  // Store the original English fallbacks if needed, or rely on i18next fallbacks
  const newsItemFallbacks = {
    "banner.pro": `Get the most out of BunkerWeb by upgrading to the PRO version. Start your 30-day free trial <a class="light-href text-white-80" target="_blank" rel="noopener" href="https://panel.bunkerweb.io/store/bunkerweb-pro?utm_campaign=self&utm_source=banner">here</a>: order a plan, then keep “Free 30 Days Trial” as the payment method at checkout.`,
    "banner.support": `Need premium support or tailored consulting around BunkerWeb? Check out our <a class="light-href text-white-80" target="_blank" rel="noopener" href="https://panel.bunkerweb.io/?utm_campaign=self&utm_source=banner#services">professional services</a>.`,
    "banner.community": `Be part of the Bunker community by joining the <a class="light-href text-white-80" target="_blank" rel="noopener" href="https://discord.bunkerweb.io/?utm_campaign=self&utm_source=banner">Discord chat</a> and following us on <a class="light-href text-white-80" target="_blank" rel="noopener" href="https://www.linkedin.com/company/bunkerity/">LinkedIn</a>.`,
  };

  let currentIndex = 0;
  const intervalTime = 7000;
  let interval;
  const $bannerText = $("#banner-text");
  const dbReadOnly = $("#db-read-only").val().trim() === "True";

  function calculateMinHeight() {
    // Create a hidden element to measure the max height
    const $measuringElement = $("<div>")
      .css({
        position: "absolute",
        visibility: "hidden",
        height: "auto",
        width: $bannerText.width(), // Set width to match the current width of the banner text container
        whiteSpace: "normal", // Change to normal for wrapping if needed
      })
      .appendTo("body");

    // Calculate the minimum height required for the banner text
    let minHeight = 0;
    newsItemsKeys.forEach((key) => {
      const translatedText = t(key, {
        defaultValue: newsItemFallbacks[key] || key,
      });
      $measuringElement.html(translatedText);
      minHeight = Math.max(minHeight, $measuringElement.outerHeight());
    });

    // Set the minimum height to avoid layout shifts
    $bannerText.css("min-height", minHeight);

    // Remove the measuring element from the DOM
    $measuringElement.remove();
  }

  // Calculate the min-height on page load
  calculateMinHeight();

  // Recalculate the min-height on window resize
  $(window).on("resize", throttle(calculateMinHeight, 200));

  const news = new News(t);
  news.init();

  function loadData() {
    const nowStamp = Math.round(Date.now() / 1000);
    const bannerRefetch = sessionStorage.getItem("bannerRefetch");
    let bannerNews = sessionStorage.getItem("bannerNews");

    // Check if cached data is expired
    if (bannerRefetch && nowStamp > bannerRefetch) {
      sessionStorage.removeItem("bannerRefetch");
      sessionStorage.removeItem("bannerNews");
      bannerNews = null;
    }

    if (bannerNews) {
      // Use cached data
      const data = JSON.parse(bannerNews);
      newsItemsKeys = data.map((item) => item.key);
    } else {
      // console.log("TODO: Fetch data from API when endpoint is available");
      // TODO: Fetch data from API when endpoint is available
      /*
      $.getJSON("https://www.bunkerweb.io/api/bw-ui-news-16")
        .done(function (res) {
          const data = res.data[0].data;
          sessionStorage.setItem("bannerNews", JSON.stringify(data));
          sessionStorage.setItem("bannerRefetch", nowStamp + 3600); // Refetch after one hour
          newsItemsKeys = data.map((item) => item.key);
        })
        .fail(function (e) {
          console.error("Failed to fetch banner news:", e);
        });
      */
    }
    newsItemsKeys.sort(() => Math.random() - 0.5);
    startInterval();
  }

  // Function to update the banner text with animation
  function updateBannerText(nextIndex) {
    // Remove any existing slide-in class to reset
    $bannerText.removeClass("slide-in").addClass("slide-out");

    setTimeout(() => {
      $bannerText.removeClass("slide-out");

      const currentKey = newsItemsKeys[nextIndex];
      const translatedText = t(currentKey, {
        defaultValue: newsItemFallbacks[currentKey] || currentKey,
      });

      // Update the text content
      const sanitizedText = DOMPurify.sanitize(translatedText, {
        USE_PROFILES: { html: true },
      });
      $bannerText.html(sanitizedText);

      // Trigger reflow to ensure the browser applies the changes
      $bannerText[0].offsetHeight;

      // Add the slide-in class to start the animation
      $bannerText.addClass("slide-in");
    }, 700);
  }

  // Function to start the automatic news rotation
  function startInterval() {
    if (newsItemsKeys.length > 0) {
      interval = setInterval(() => {
        currentIndex = (currentIndex + 1) % newsItemsKeys.length;
        updateBannerText(currentIndex);
      }, intervalTime);
    }
  }

  // Reset interval when user interacts
  function resetInterval() {
    clearInterval(interval);
    startInterval();
  }

  // Click event handler for the "next-news" icon
  $("#next-news").on("click", function () {
    currentIndex = (currentIndex + 1) % newsItemsKeys.length;
    updateBannerText(currentIndex);
    resetInterval();
  });

  if ($bannerText.length) {
    loadData();
    if (newsItemsKeys.length > 0) {
      // Initial display using the first key
      updateBannerText(0);
    }
  }

  // Read-only notice (flash.html): shown once per tab until closed.
  const roToast = document.getElementById("ro-toast");
  if (roToast) {
    let closed = false;
    try {
      closed = sessionStorage.getItem("bwReadOnlyNoticeClosed") === "1";
    } catch (e) {
      // Storage unavailable (private mode): show it.
    }
    roToast.hidden = closed;
    document.getElementById("ro-toast-close")?.addEventListener("click", () => {
      roToast.hidden = true;
      try {
        sessionStorage.setItem("bwReadOnlyNoticeClosed", "1");
      } catch (e) {
        // Storage unavailable (private mode): closed for this page only.
      }
    });
  }

  // Notifications drawer: the session's flash history. Read state lives in this tab only
  // (sessionStorage, keyed by message time + text); Clear all is a separate action that empties
  // the history on the server.
  const NOTIFICATIONS_READ_KEY = "bwNotificationsRead";
  let notificationsFilter = "unread";
  let notificationsQuery = "";
  let notificationsType = "";

  const notificationItems = () =>
    Array.from(document.querySelectorAll("#notifications-list .nd-item"));

  const notificationId = (item) =>
    `${item.getAttribute("data-notif-time") || ""}|${(
      item.querySelector(".nd-desc")?.textContent || ""
    )
      .trim()
      .slice(0, 160)}`;

  const readNotificationIds = () => {
    try {
      return new Set(
        JSON.parse(sessionStorage.getItem(NOTIFICATIONS_READ_KEY) || "[]"),
      );
    } catch (e) {
      return new Set();
    }
  };

  const writeNotificationIds = (ids) => {
    try {
      sessionStorage.setItem(NOTIFICATIONS_READ_KEY, JSON.stringify([...ids]));
    } catch (e) {
      // Storage unavailable (private mode): read state holds until the next page load.
    }
  };

  const notificationGroup = (item) => {
    const time = new Date(item.getAttribute("data-notif-time"));
    if (isNaN(time)) return "earlier";
    const startOfToday = new Date();
    startOfToday.setHours(0, 0, 0, 0);
    if (time >= startOfToday) return "today";
    const startOfYesterday = new Date(startOfToday);
    startOfYesterday.setDate(startOfYesterday.getDate() - 1);
    return time >= startOfYesterday ? "yesterday" : "earlier";
  };

  function renderNotifications() {
    const items = notificationItems();
    const read = readNotificationIds();
    const list = document.getElementById("notifications-list");
    let unread = 0;

    document
      .querySelectorAll("#notifications-list .nd-group")
      .forEach((group) => group.remove());

    let lastGroup = null;
    let visible = 0;
    let inTab = 0;
    const query = notificationsQuery.trim().toLowerCase();
    items.forEach((item) => {
      const isRead = read.has(notificationId(item));
      if (!isRead) unread += 1;
      item.classList.toggle("is-unread", !isRead);
      item.querySelector(".nd-unread-label")?.toggleAttribute("hidden", isRead);
      item.querySelector(".nd-mark")?.toggleAttribute("hidden", isRead);
      const tabShown = notificationsFilter === "all" || !isRead;
      if (tabShown) inTab += 1;
      const shown =
        tabShown &&
        (!notificationsType ||
          item.getAttribute("data-notif-type") === notificationsType) &&
        (!query || item.textContent.toLowerCase().includes(query));
      item.hidden = !shown;
      if (!shown) return;
      visible += 1;
      const group = notificationGroup(item);
      if (group !== lastGroup) {
        lastGroup = group;
        const heading = document.createElement("li");
        heading.className = "nd-group";
        heading.setAttribute("role", "presentation");
        const title = document.createElement("h3");
        title.className = "nd-group-title";
        title.textContent = t(`shell.notifications.group_${group}`);
        heading.append(title);
        list.insertBefore(heading, item);
      }
    });

    const total = items.length;
    const countLabel = document.getElementById("notifications-count");
    if (countLabel) {
      countLabel.textContent = !total
        ? ""
        : unread
          ? t("shell.notifications.unread_count", {
              count: unread,
              interpolation: { escapeValue: false },
            })
          : t("shell.notifications.all_read");
    }
    const unreadBadge = document.getElementById("notifications-unread-count");
    if (unreadBadge) {
      unreadBadge.textContent = unread;
      unreadBadge.hidden = !unread;
    }
    const markAll = document.getElementById("notifications-mark-all");
    if (markAll) markAll.disabled = !unread;
    document
      .getElementById("notifications-none-unread")
      ?.toggleAttribute("hidden", !total || inTab > 0);
    // Something in the tab, but the search or the type filter hides all of it.
    document
      .getElementById("notifications-no-match")
      ?.toggleAttribute("hidden", !inTab || visible > 0);
    list?.toggleAttribute("hidden", !visible);
    document
      .querySelector("#side-offcanvas-notifications .nd-filters")
      ?.toggleAttribute("hidden", !total);

    const $notificationsBadge = $("#unread-notifications");
    if ($notificationsBadge.length) {
      $notificationsBadge.contents().first()[0].textContent = ` ${unread} `;
      $notificationsBadge.toggleClass("d-none", !unread);
    }
  }

  renderNotifications();

  $(document).on("click", "[data-nd-filter]", function () {
    notificationsFilter = this.getAttribute("data-nd-filter");
    document.querySelectorAll("[data-nd-filter]").forEach((button) => {
      const active = button === this;
      button.classList.toggle("on", active);
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    renderNotifications();
  });

  $(document).on("input", "#notifications-search", function () {
    notificationsQuery = this.value;
    renderNotifications();
  });

  $(document).on("change", "#notifications-type", function () {
    notificationsType = this.value;
    renderNotifications();
  });

  $(document).on("click", "[data-nd-read]", function () {
    const item = this.closest(".nd-item");
    if (!item) return;
    const ids = readNotificationIds();
    ids.add(notificationId(item));
    writeNotificationIds(ids);
    renderNotifications();
  });

  $(document).on("click", "#notifications-mark-all", function () {
    const ids = readNotificationIds();
    notificationItems().forEach((item) => ids.add(notificationId(item)));
    writeNotificationIds(ids);
    renderNotifications();
  });

  // Clear notifications logic (see saveTheme below: no debounce, keepalive request -- a
  // debounced click action is dropped the same way a debounced theme write is).
  const clearNotifications = (rootUrl) => {
    const csrfToken = $("#csrf_token").val();
    const data = new FormData();
    data.append("csrf_token", csrfToken);

    if (!rootUrl) {
      return;
    }

    fetch(rootUrl.replace(/\/profile$/, "/clear_notifications"), {
      method: "POST",
      credentials: "same-origin",
      body: data,
      keepalive: true,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error("Network response was not ok");
        }
        $("#notifications-toast-container").empty().addClass("d-none");
        try {
          sessionStorage.removeItem(NOTIFICATIONS_READ_KEY);
        } catch (e) {
          // Storage unavailable (private mode): non-fatal.
        }
        renderNotifications();
        $("#side-offcanvas-notifications .nd-bar").hide();
        $("#notifications-empty-state").removeClass("d-none").show();
      })
      .catch((error) => {
        console.error(
          "There was a problem with the clear notifications operation:",
          error,
        );
      });
  };

  $(document).on("click", "#clear-notifications-btn", function () {
    clearNotifications($(this).data("root-url"));
  });

  // Per-tab record of a mode choice whose /set_theme write has not been acknowledged yet.
  // sessionStorage: it must survive the navigation that causes the race, and it must not leak
  // into other tabs or outlive the tab. Only a fresh marker is replayed: the race it covers
  // resolves in milliseconds, while a stale one left by another tab would fight that tab for
  // the stored mode on every navigation.
  const PENDING_THEME_TTL = 15000;
  const PENDING_THEME_MODES = ["light", "dark", "system"];

  const readPendingTheme = () => {
    try {
      const [mode, at] = (sessionStorage.getItem("pendingTheme") || "").split(
        "|",
      );
      if (!PENDING_THEME_MODES.includes(mode)) return null;
      if (!(Date.now() - Number(at) < PENDING_THEME_TTL)) {
        sessionStorage.removeItem("pendingTheme");
        return null;
      }
      return mode;
    } catch (e) {
      return null;
    }
  };

  const setPendingTheme = (mode) => {
    try {
      sessionStorage.setItem("pendingTheme", `${mode}|${Date.now()}`);
    } catch (e) {
      // Storage unavailable (private mode): non-fatal.
    }
  };

  const clearPendingTheme = () => {
    try {
      sessionStorage.removeItem("pendingTheme");
    } catch (e) {
      // Storage unavailable (private mode): non-fatal.
    }
  };

  // One-shot user action: post it right away and mark the request keepalive so a navigation
  // started just after the toggle cannot cancel it. A debounce here dropped the write entirely
  // when the user clicked a link within a second of toggling, and the next page then re-derived
  // its paint from the stale DB theme with no client-side path left to reconcile or resave it.
  const saveTheme = (rootUrl, theme, mode) => {
    const csrfToken = $("#csrf_token").val();

    const data = new FormData();
    // `theme` is always a RESOLVED value (light|dark) so bw_ui_users.theme -- and therefore
    // THEMES_ENUM and the schema -- never has to grow a third value. `mode` is the user's
    // actual choice and lives in the per-user preference table (#3820).
    data.append("theme", theme);
    data.append("mode", mode || theme);
    data.append("csrf_token", csrfToken);

    fetch(rootUrl, {
      method: "POST",
      body: data,
      keepalive: true,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error("Network response was not ok");
        }
        // Not cleared here: a page whose render started before this write committed can
        // still be showing the old mode. The marker is dropped by the next render that
        // agrees with it (or when it expires).
      })
      .catch((error) => {
        console.error("There was a problem with the fetch operation:", error);
      });
  };

  // Theme mode: "system" follows the OS and keeps following it, so a machine that flips at
  // dusk flips the UI with it, without a reload (#3820). The mode is what the user chose;
  // what gets painted -- and what the server stores -- is always the resolved light|dark.
  const themeMediaQuery =
    window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)");

  function osTheme() {
    return themeMediaQuery && themeMediaQuery.matches ? "dark" : "light";
  }

  function resolveMode(mode) {
    return mode === "system" ? osTheme() : mode;
  }

  // One listener for the life of the page; it does nothing unless the mode is "system", so
  // switching back to an explicit choice cannot leave the OS still driving the theme.
  if (
    themeMediaQuery &&
    typeof themeMediaQuery.addEventListener === "function"
  ) {
    themeMediaQuery.addEventListener("change", function () {
      if (window.__bwThemeMode !== "system") return;
      applyTheme("system", $("#theme-toggle").data("root-url") || null, true);
    });
  }

  // Server renders the authoritative theme on <html> and #theme; anon pages get
  // it resolved into window.__bwResolvedTheme by the head script. Repaint only
  // when it differs from what was painted -> logged-in is a no-op (zero flicker).
  const serverTheme = ($("#theme").val() || "light").trim();
  // base.html stamps the stored MODE here before this file runs; with no stored mode the
  // column value is the choice, which is the pre-1.7 behaviour.
  const serverMode = window.__bwThemeMode === "system" ? "system" : serverTheme;
  window.__bwThemeMode = serverMode;
  const desiredTheme =
    serverMode === "system"
      ? osTheme()
      : typeof window.__bwResolvedTheme === "string"
        ? window.__bwResolvedTheme
        : serverTheme;

  const isAuthenticated = $("body").attr("data-authenticated") === "true";

  // A toggle followed immediately by a navigation leaves /set_theme in flight while the next
  // page is already being rendered, so that page can still read the previous mode from the
  // database -- there is no anti-FOUC script to catch it either, since that only runs for
  // anonymous or system-mode pages (base.html). The tab remembers the intent until the write
  // is acknowledged; whatever is left over is replayed here.
  const pendingMode = readPendingTheme();
  const replayPending = pendingMode !== null && pendingMode !== serverMode;
  if (pendingMode !== null && !replayPending) {
    clearPendingTheme(); // the database caught up on its own
  }

  if (isAuthenticated) {
    try {
      // The MODE, not the painted value: caching a resolved light|dark under "system" is
      // exactly how the OS stops being followed at the next load.
      localStorage.setItem("theme", replayPending ? pendingMode : serverMode); // sync cache with DB
    } catch (e) {
      // Storage unavailable (private mode): non-fatal.
    }
  }
  // Anon pages: only an explicit toggle may persist; an OS-resolved write here
  // would masquerade as a choice and freeze live OS tracking (base.html).

  if (replayPending) {
    // An unacknowledged choice from the previous page: repaint it and re-send the write
    // (rootUrl passed), so the database stops disagreeing with the tab instead of dropping
    // it a second time. `applyTheme` itself stamps `window.__bwThemeMode` from this argument.
    applyTheme(pendingMode, $("#dark-mode-toggle").data("root-url"));
  } else if (desiredTheme !== serverTheme) {
    // <html> already fixed pre-paint; reconcile body assets only.
    //
    // Pass the MODE, not the resolved value. `applyTheme` stamps whatever it is given onto
    // `window.__bwThemeMode`, and this branch is exactly the state a "system" user lands in
    // when the column disagrees with the current OS resolution -- handing it "dark" here
    // would kill the media-query listener for the page and write `dark` into the profile
    // select, which is the "System snapped back to Light" defect all over again.
    // `resolveMode("system")` paints the same thing `desiredTheme` holds.
    applyTheme(serverMode === "system" ? "system" : desiredTheme);
  }

  // The navbar offers Light / Dark / System as a menu; #dark-mode-toggle stays in the page as a
  // hidden checkbox because chart and editor scripts redraw on its `change`. That change is
  // fired from the menu handler below, flagged so it does not apply the theme a second time.
  // The login and setup pages still carry the visible switch.
  let themeMenuBridge = false;

  function syncThemeMenu(mode) {
    const icons = { light: "bx-sun", dark: "bx-moon", system: "bx-desktop" };
    $("[data-theme-mode]").each(function () {
      $(this).attr(
        "aria-checked",
        String(this.getAttribute("data-theme-mode") === mode),
      );
    });
    const $toggle = $("#theme-menu-toggle");
    if (!$toggle.length) return;
    $toggle
      .find(".theme-mode-icon")
      .attr("class", `theme-mode-icon bx ${icons[mode] || icons.light}`);
    $toggle.attr(
      "aria-label",
      `${t("shell.theme.title")}: ${t(`theme.${mode}`)}`,
    );
  }

  $(document).on("click", "[data-theme-mode]", function () {
    const $bridge = $("#dark-mode-toggle");
    applyTheme(
      this.getAttribute("data-theme-mode"),
      $bridge.data("root-url"),
      true,
    );
    themeMenuBridge = true;
    $bridge.trigger("change");
    themeMenuBridge = false;
  });

  // Explicit user choice -> always persist, even on anon pages.
  $("#dark-mode-toggle").on("change", function () {
    if (themeMenuBridge) return;
    const darkMode = $(this).prop("checked");
    const theme = darkMode ? "dark" : "light";
    applyTheme(theme, $(this).data("root-url"), true);
  });

  // Profile page theme <select>: live-apply on change so the control and the
  // rendered theme never disagree (persists like the navbar toggle).
  $("#theme-toggle").on("change", function () {
    applyTheme($(this).val(), $(this).data("root-url"), true);
  });

  // On login, submit the user's EXPLICIT theme choice so it persists to the
  // profile (login.py reads [name='theme']). localStorage only ever holds
  // explicit toggles -- never OS-resolved themes -- so this write can't clobber
  // a saved preference; setting it at submit time overrides any OS-resolved
  // value the anti-FOUC script (base.html) placed in the field on page load.
  // #login-form only exists on the login page, so this handler is inert elsewhere.
  $("#login-form").on("submit", function () {
    let choice = "";
    try {
      const s = localStorage.getItem("theme");
      if (s === "light" || s === "dark") choice = s;
    } catch (e) {
      // Storage unavailable (private mode): submit empty -> keep DB theme.
    }
    $(this).find("[name='theme']").val(choice);
  });

  // persist gates the localStorage write; the anon initial reconcile must not
  // persist (see above).
  function applyTheme(theme, rootUrl = null, persist = isAuthenticated) {
    $themeSelector = $("#theme-toggle");

    // "system" is a MODE, never a painted value: resolve it here and remember the choice so
    // the media-query listener above knows whether it is still allowed to repaint.
    const mode = theme === "system" ? "system" : theme;
    window.__bwThemeMode = mode;
    theme = resolveMode(theme);

    if (theme === "dark") {
      $("html")
        .removeClass("light-style")
        .addClass("dark-style dark")
        .attr("data-bs-theme", "dark");
      $(".btn-outline-dark")
        .addClass("btn-outline-light")
        .removeClass("btn-outline-dark");
      $(".btn-dark").addClass("btn-light").removeClass("btn-dark");
      $(".bg-white").addClass("bg-dark").removeClass("bg-white");
      $(".bs-toast.bg-white").addClass("bg-dark").removeClass("bg-white");
      $(".bg-light-subtle")
        .addClass("bg-dark-subtle")
        .removeClass("bg-light-subtle");
      $(".dark-mode-toggle-icon").removeClass("bx-sun").addClass("bx-moon");
      $("#dark-mode-toggle").prop("checked", true);
      $("[alt='BunkerWeb logo']")
        .not(".bw-logo-light, .bw-logo-dark")
        .attr("src", $("#bw-logo-white").val());
      $("[alt='User Avatar']").attr("src", $("#avatar-url-white").val());
    } else {
      $("html")
        .removeClass("dark-style dark")
        .addClass("light-style")
        .attr("data-bs-theme", null);
      $(".btn-outline-light")
        .addClass("btn-outline-dark")
        .removeClass("btn-outline-light");
      $(".bs-toast.bg-dark").addClass("bg-white").removeClass("bg-dark");
      $(".btn-light").addClass("btn-dark").removeClass("btn-light");
      $(".bg-dark").addClass("bg-white").removeClass("bg-dark");
      $(".bg-dark-subtle")
        .addClass("bg-light-subtle")
        .removeClass("bg-dark-subtle");
      $(".dark-mode-toggle-icon").removeClass("bx-moon").addClass("bx-sun");
      $("#dark-mode-toggle").prop("checked", false);
      $("[alt='BunkerWeb logo']")
        .not(".bw-logo-light, .bw-logo-dark")
        .attr("src", $("#bw-logo").val());
      $("[alt='User Avatar']").attr("src", $("#avatar-url").val());
    }

    // Update input values. The profile select also carries name="theme", but it holds the
    // MODE -- writing the resolved value into it snaps "System" straight back to "Light" the
    // moment the theme is applied, which is exactly what a browser pass caught.
    $("#theme").val(theme);
    $("[name='theme']").not("#theme-toggle").val(theme);
    $themeSelector.val(mode);
    syncThemeMenu(mode);
    if (persist) {
      try {
        // In "system" mode the stored value is the mode itself: base.html's pre-paint script
        // treats anything that is not light|dark as "follow the OS", so a resolved value
        // written here would silently become an explicit choice at the next load.
        localStorage.setItem("theme", mode === "system" ? "system" : theme);
      } catch (e) {
        // Storage unavailable (private mode / disabled): non-fatal.
      }
    }

    if (!rootUrl || window.location.pathname.includes("/setup") || dbReadOnly)
      return;

    setPendingTheme(mode);
    saveTheme(rootUrl.replace(/\/profile$/, "/set_theme"), theme, mode);
  }

  $("#pluginsCollapse").on("show.bs.collapse", function () {
    sessionStorage.setItem("pluginsCollapse", "show");
  });

  $("#pluginsCollapse").on("hide.bs.collapse", function () {
    sessionStorage.setItem("pluginsCollapse", "hide");
  });

  const pluginsCollapse = sessionStorage.getItem("pluginsCollapse");
  if (pluginsCollapse === "hide") {
    $("#pluginsCollapse").collapse("hide");
  }

  $("#extraPagesCollapse").on("show.bs.collapse", function () {
    sessionStorage.setItem("extraPagesCollapse", "show");
  });

  $("#extraPagesCollapse").on("hide.bs.collapse", function () {
    sessionStorage.setItem("extraPagesCollapse", "hide");
  });

  const extraPagesCollapse = sessionStorage.getItem("extraPagesCollapse");
  if (extraPagesCollapse === "hide") {
    $("#extraPagesCollapse").collapse("hide");
  }

  $("#feedback-toast-container .bs-toast").each(function () {
    const toast = new bootstrap.Toast(this);
    toast.show();
  });

  if (typeof i18next !== "undefined") {
    i18next.on("languageChanged", () => {
      if ($bannerText.length && newsItemsKeys.length > 0) {
        updateBannerText(currentIndex); // Re-translate the current banner item
      }
    });
  }
});
