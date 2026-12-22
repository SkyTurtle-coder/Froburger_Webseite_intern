(() => {
    const card = document.querySelector("[data-birthday-date]");
    if (!card) return;

    const canvas = card.querySelector("[data-birthday-confetti]");
    const motionPreference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const calendar = new Intl.DateTimeFormat("en", {
        timeZone: card.dataset.birthdayTimezone,
        year: "numeric", month: "2-digit", day: "2-digit",
    });
    const colors = ["#245c2b", "#ffffff", "#d87836"];
    const duration = 4000;
    let frame = 0;

    function stop() {
        cancelAnimationFrame(frame);
        if (canvas) canvas.hidden = true;
    }

    function celebrate() {
        stop();
        if (!canvas || motionPreference.matches) return;

        const context = canvas.getContext("2d");
        const {width, height} = card.getBoundingClientRect();
        if (!context || !width || !height) return;

        const density = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.round(width * density);
        canvas.height = Math.round(height * density);
        context.scale(density, density);
        canvas.hidden = false;

        const particles = Array.from({length: 24}, (_, index) => ({
            x: width * (.1 + .8 * Math.random()),
            delay: Math.random() * 950,
            size: 3 + Math.random() * 3,
            drift: (Math.random() - .5) * 48,
            rotation: Math.random() * Math.PI,
            color: colors[index % colors.length],
        }));
        const startedAt = performance.now();

        function draw(now) {
            context.clearRect(0, 0, width, height);
            if (now - startedAt >= duration) {
                stop();
                return;
            }
            for (const particle of particles) {
                const age = now - startedAt - particle.delay;
                if (age < 0) continue;

                const progress = age / (duration - particle.delay);
                context.save();
                context.globalAlpha = .75 * Math.min(progress * 10, (1 - progress) * 3, 1);
                context.translate(particle.x + particle.drift * progress, progress * height * .88);
                context.rotate(particle.rotation + progress * 2);
                context.fillStyle = particle.color;
                context.shadowColor = "#0003";
                context.shadowBlur = 2;
                context.fillRect(0, 0, particle.size, particle.size * 1.5);
                context.restore();
            }
            frame = requestAnimationFrame(draw);
        }
        frame = requestAnimationFrame(draw);
    }

    window.addEventListener("pageshow", event => {
        if (event.persisted) {
            const date = Object.fromEntries(calendar.formatToParts().map(({type, value}) => [type, value]));
            if (`${date.year}-${date.month}-${date.day}` !== card.dataset.birthdayDate) {
                window.location.reload();
                return;
            }
        }
        celebrate();
    });
    window.addEventListener("pagehide", stop);
    motionPreference.addEventListener("change", event => {
        if (event.matches) stop();
    });
})();
