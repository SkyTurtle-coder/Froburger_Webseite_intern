# Activation tutorial

The help template embeds the MP4 at the end of the first section, after the
password rules. It uses native controls, inline playback and `preload="none"`.
The written instructions remain available independently of the video.

The player sits in a full-column white details/summary card, initially collapsed, with a green SVG poster and a
keyboard-accessible play button. `static/js/help.js` enhances the initial start;
native controls remain available during playback and without JavaScript. Closing
the card pauses playback. The title card opens with mouse, touch or keyboard,
including without JavaScript. Include
`static/images/help/activation-poster.svg`, `static/js/help.js` and the updated
`static/css/app.css` when deploying; `collectstatic` fingerprints these assets.

Local original: `media/help-videos/Konto_aktivieren.mp4` (199,518,022 bytes).
Prepared public copy: `media/public/help-videos/konto-aktivieren.83aec8b5405e.mp4`.
The filename contains a SHA-256 prefix; future replacements need a new filename
and template URL so browsers cannot reuse a stale video.

Media files are intentionally excluded from Git. Deploy the prepared public copy
to `/srv/avf-intern/media/public/help-videos/` with read permission for nginx,
before deploying the template and CSS and running `collectstatic`. The existing
nginx `/media/public/` location serves this path, including byte-range requests.
Do not publish the whole private media directory. No database migration is needed.

The file contains H.264 video and AAC audio, with the MP4 index before media data
(fast start). It has not been recompressed. No transcript/subtitle file was supplied.
