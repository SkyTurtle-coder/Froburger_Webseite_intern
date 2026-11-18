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


/* Keep native playback controls; enhance only the initial play action. */
(function () {
    document.querySelectorAll(".help-video").forEach(function (card) {
        var video = card.querySelector("video");
        var button = card.querySelector(".help-video__play");
        var error = card.querySelector(".help-video__error");
        if (!video || !button) { return; }
        card.addEventListener("toggle", function () {
            if (!card.open) { video.pause(); }
        });
        video.controls = false;
        button.hidden = false;
        function showControls() {
            button.hidden = true;
            video.controls = true;
        }
        video.addEventListener("play", showControls);
        function showError() {
            showControls();
            if (error) { error.hidden = false; }
        }
        video.addEventListener("error", showError);
        video.querySelectorAll("source").forEach(function (source) {
            source.addEventListener("error", showError);
        });
        button.addEventListener("click", function () {
            showControls();
            video.tabIndex = 0;
            video.focus();
            var attempt = video.play();
            if (attempt && attempt.catch) {
                attempt.catch(function () {
                    if (error) { error.hidden = false; }
                });
            }
        });
    });
})();
