/* 首頁的店家地圖，以及店家設定頁的位置標示。
   底圖：內政部國土測繪中心「臺灣通用電子地圖」（免申請、免金鑰的 WMTS 服務）。 */
(() => {
  "use strict";

  const TILE_URL = "https://wmts.nlsc.gov.tw/wmts/EMAP/default/GoogleMapsCompatible/{z}/{y}/{x}";
  const CREDITS = '底圖 &copy; <a href="https://maps.nlsc.gov.tw/" target="_blank" rel="noopener noreferrer">內政部國土測繪中心</a>'
    + '｜部分座標 &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> 貢獻者';
  const NEARBY_METRES = 1000;

  // 店名是店家自己填的，一律以純文字放進畫面，不組 HTML 字串。
  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function showMessage(box, text) {
    let message = box.querySelector(".map-message");
    if (!message) box.append(message = element("p", "map-message"));
    message.textContent = text;
  }

  function pin(text, modifier) {
    return L.divIcon({
      className: "map-pin", html: element("span", `map-badge ${modifier || ""}`, String(text)),
      iconSize: [28, 28], popupAnchor: [0, -12],
    });
  }

  // 第一個畫面直接定位到 bounds，不從別處縮放過來，載入中點選店家才不會被動畫蓋掉。
  function createMap(box, bounds, maxZoom) {
    box.querySelector(".map-message")?.remove();
    const map = L.map(box, { scrollWheelZoom: false, minZoom: 8, maxZoom: 19 });
    map.fitBounds(bounds, { padding: [30, 30], maxZoom });
    map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener noreferrer">Leaflet</a>');
    // 點過地圖才啟用滾輪縮放，捲動頁面時才不會被地圖攔下來。
    map.on("focus", () => map.scrollWheelZoom.enable());
    map.on("blur", () => map.scrollWheelZoom.disable());
    const tiles = L.tileLayer(TILE_URL, { maxZoom: 19, attribution: CREDITS }).addTo(map);
    let loaded = false;
    tiles.on("tileload", () => { loaded = true; box.querySelector(".map-message")?.remove(); });
    tiles.on("tileerror", () => { if (!loaded) showMessage(box, "底圖暫時無法載入，標記與店家清單仍可使用。"); });
    return map;
  }

  function popup(store) {
    const box = element("div", "map-popup");
    const actions = element("div", "map-popup-actions");
    const details = element("a", "button-outline", "查看店家 →");
    details.href = store.url;
    const walk = element("a", "button-outline", "步行導航 ↗");
    walk.href = store.walk;
    walk.target = "_blank";
    walk.rel = "noopener noreferrer";
    actions.append(details, walk);
    box.append(element("span", "pill", store.type), element("strong", "", store.name),
      element("p", "", store.address), element("p", "", `營業時間：${store.hours}`),
      element("p", "map-popup-count", `${store.distance} · 販售中 ${store.count} 項商品`), actions);
    return box;
  }

  function storeMap(box) {
    const { origin, stores } = JSON.parse(document.getElementById("map-data").textContent);
    const start = L.latLng(origin.latitude, origin.longitude);
    const links = [...document.querySelectorAll("[data-map-store]")];
    // 預設畫面只涵蓋步行範圍，外縣市的店家不會把地圖拉遠。
    const nearby = stores.map((store) => L.latLng(store.latitude, store.longitude))
      .filter((point) => start.distanceTo(point) <= NEARBY_METRES);
    const area = L.latLngBounds([start, ...nearby]);
    const map = createMap(box, area, 17);

    L.marker(start, { icon: pin("起", "origin"), interactive: false, zIndexOffset: 1000 }).addTo(map)
      .bindTooltip(element("span", "", origin.name),
        { permanent: true, direction: "bottom", offset: [0, 12], className: "map-label" });

    const markers = stores.map((store, index) => {
      const marker = L.marker([store.latitude, store.longitude],
        { icon: pin(index + 1), riseOnHover: true, zIndexOffset: (stores.length - index) * 10 })
        .bindPopup(popup(store), { maxWidth: 270 })
        .bindTooltip(element("span", "", store.name), { direction: "top", offset: [0, -12], className: "map-label" })
        .addTo(map);
      marker.getElement().setAttribute("aria-label", store.name);
      marker.on("popupopen", () => { marker.closeTooltip(); links[index]?.setAttribute("aria-current", "true"); });
      marker.on("tooltipopen", () => { if (marker.isPopupOpen()) marker.closeTooltip(); });
      marker.on("popupclose", () => links[index]?.removeAttribute("aria-current"));
      return marker;
    });

    const reset = L.control({ position: "topleft" });
    reset.onAdd = () => {
      const bar = element("div", "leaflet-bar");
      const button = element("button", "map-reset", origin.short_name);
      button.type = "button";
      button.title = `回到${origin.name}`;
      button.addEventListener("click", () => { map.closePopup(); map.fitBounds(area, { padding: [30, 30], maxZoom: 17 }); });
      L.DomEvent.disableClickPropagation(bar);
      bar.append(button);
      return bar;
    };
    reset.addTo(map);

    links.forEach((link, index) => link.addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      map.setView(markers[index].getLatLng(), Math.max(map.getZoom(), 18), { animate: false });
      markers[index].openPopup();
      box.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }));
  }

  function locationPicker(box) {
    const { latitude, longitude, address, csrf_token: csrf } = box.closest("form").elements;
    const status = document.getElementById("location-status");
    const start = L.latLng(Number(box.dataset.latitude), Number(box.dataset.longitude));
    const saved = latitude.value && longitude.value ? L.latLng(Number(latitude.value), Number(longitude.value)) : null;
    const map = createMap(box, L.latLngBounds([saved || start]), saved ? 18 : 17);
    let marker = null;
    let lookup = 0;

    function show(point) {
      if (!marker) {
        marker = L.marker(point, { icon: pin("店"), draggable: true, autoPan: true }).addTo(map);
        marker.on("dragend", () => place(marker.getLatLng()));
      }
      marker.setLatLng(point);
    }
    function place(point, note) {
      lookup += 1; // 手動標示後，還在路上的地址查詢結果就不再採用。
      show(point);
      latitude.value = point.lat.toFixed(6);
      longitude.value = point.lng.toFixed(6);
      status.textContent = `${note || "已標示新位置"}，距${box.dataset.originName}約 ${Math.round(start.distanceTo(point))} 公尺，按「儲存店家資料」後生效。`;
    }
    const FAILED = {
      incomplete: "請輸入完整地址（含縣市、路名與門牌號碼）才能自動定位，也可以直接點選地圖標示。",
      missing: "地圖資料中找不到這個門牌，請直接點選地圖標示位置。",
      unavailable: "自動定位暫時無法使用，請稍後再試，或直接點選地圖標示位置。",
    };
    // 地址輸入完成（離開欄位）才查一次；定位服務不允許邊打字邊查。
    async function locate() {
      const text = address.value.trim();
      if (!text) return;
      const current = lookup += 1;
      status.textContent = "正在依地址定位…";
      let result;
      try {
        const response = await fetch(box.dataset.locateUrl, {
          method: "POST", headers: { "X-CSRFToken": csrf.value }, body: new URLSearchParams({ address: text }),
        });
        result = await response.json();
      } catch {
        result = { status: "unavailable" };
      }
      if (current !== lookup) return;
      if (result.status !== "found") {
        status.textContent = FAILED[result.status] || FAILED.unavailable;
        return;
      }
      const point = L.latLng(result.latitude, result.longitude);
      place(point, result.exact ? "已依地址自動標示位置" : "已依主門牌標示約略位置，可拖曳標記微調");
      map.setView(point, 18);
    }
    map.on("click", (event) => place(event.latlng.wrap()));
    address.addEventListener("change", locate);
    if (saved) show(saved);
    else locate();
  }

  const boxes = document.querySelectorAll("[data-store-map], [data-location-picker]");
  if (!window.L) {
    boxes.forEach((box) => showMessage(box, "地圖元件無法載入，請檢查網路連線後重新整理。"));
    return;
  }
  boxes.forEach((box) => ("storeMap" in box.dataset ? storeMap : locationPicker)(box));
})();
