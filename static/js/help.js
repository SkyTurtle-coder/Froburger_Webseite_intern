/* Public help page: marks the section currently being read in the side rail.
   The rail works as plain links without this script. */
(function () {
    var links = document.querySelectorAll(".help-rail__link");
    if (!links.length || !("IntersectionObserver" in window)) { return; }

    var byId = {};
    var visible = {};
    links.forEach(function (link) { byId[link.getAttribute("href").slice(1)] = link; });

    var observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) { visible[entry.target.id] = entry.isIntersecting; });
        var ids = Object.keys(byId).filter(function (id) { return visible[id]; });
        if (!ids.length) { return; }
        // Two sections can sit side by side; prefer the one the visitor jumped to.
        var hash = window.location.hash.slice(1);
        var active = ids.indexOf(hash) !== -1 ? hash : ids[0];
        links.forEach(function (link) { link.removeAttribute("aria-current"); });
        byId[active].setAttribute("aria-current", "location");
    }, { rootMargin: "-25% 0px -65% 0px" });

    Object.keys(byId).forEach(function (id) {
        var section = document.getElementById(id);
        if (section) { observer.observe(section); }
    });
})();


/* Load adaptive media only after a deliberate play action. */
(function () {
    document.querySelectorAll(".help-video").forEach(function (card) {
        var video = card.querySelector("video");
        var button = card.querySelector(".help-video__play");
        var error = card.querySelector(".help-video__error");
        if (!video || !button) { return; }
        var fallback = video.querySelector("source").src;
        var manifest = video.dataset.hlsSrc;
        var hls = null;
        var mode = "mp4";
        var switchedToFallback = false;
        var stopped = false;
        video.controls = false;
        button.hidden = false;
        function showControls() { button.hidden = true; video.controls = true; }
        function showError() { showControls(); if (error) { error.hidden = false; } }
        function play() {
            var attempt = video.play();
            if (attempt && attempt.catch) {
                attempt.catch(function (failure) {
                    if (failure.name !== "AbortError") { showError(); }
                });
            }
        }
        function useFallback() {
            if (switchedToFallback) { showError(); return; }
            switchedToFallback = true;
            mode = "mp4";
            var position = video.currentTime || 0;
            var shouldPlay = card.open;
            if (hls) { hls.destroy(); hls = null; }
            stopped = false;
            video.src = fallback;
            video.addEventListener("loadedmetadata", function () {
                if (position > 0 && position < video.duration) { video.currentTime = position; }
            }, { once: true });
            if (shouldPlay) { play(); }
        }
        function mediaError() {
            if (mode !== "mp4") { useFallback(); } else { showError(); }
        }
        video.addEventListener("error", mediaError);
        video.querySelectorAll("source").forEach(function (source) { source.addEventListener("error", mediaError); });
        video.addEventListener("playing", function () { if (error) { error.hidden = true; } });
        video.addEventListener("play", function () {
            showControls();
            if (hls && stopped) { stopped = false; hls.startLoad(video.currentTime); }
        });
        card.addEventListener("toggle", function () {
            if (!card.open) {
                video.pause();
                if (hls) { hls.stopLoad(); stopped = true; }
            }
        });
        button.addEventListener("click", function () {
            showControls();
            video.tabIndex = 0;
            video.focus();
            if (manifest && video.canPlayType("application/vnd.apple.mpegurl")) {
                mode = "native-hls";
                video.src = manifest;
            } else if (manifest && window.Hls && window.Hls.isSupported()) {
                mode = "hls-js";
                try {
                    hls = new window.Hls({
                        enableWorker: false, startLevel: 0, capLevelToPlayerSize: true,
                        maxDevicePixelRatio: 1.5, maxBufferLength: 30,
                        maxMaxBufferLength: 60, backBufferLength: 15
                    });
                    hls.on(window.Hls.Events.ERROR, function (event, data) {
                        if (data.fatal) { useFallback(); }
                    });
                    hls.loadSource(manifest);
                    hls.attachMedia(video);
                } catch (failure) { useFallback(); return; }
            }
            play();
        });
        window.addEventListener("pagehide", function () {
            video.pause();
            if (hls) { hls.stopLoad(); stopped = true; }
        });
    });
})();
