/* The free tools (/tools) and the two automation pages built around
 * Autopilot (/auto-clip, /youtube-automation).
 *
 * Tool pages carry `tool: { entry, html }`. The html is the tool's real form,
 * rendered straight into the static document right under the H1, so it is in
 * the raw HTML a crawler reads and it is the first thing a visitor sees; the
 * entry (dashboard/tools/*.js, built by Vite) only wires it up.
 *
 * House rules that apply to every line here (seo-work REGLAS.md): nothing
 * invented, every number dated and sourced, no em dashes, no filler copy.
 */

import { SITE } from './data.js'
import { esc } from './render.js'

const PUBLISHED = '2026-09-23'

const faqBlock = (faq) =>
  `<h2>Common questions</h2><dl class="faq">${faq
    .map((f) => `<dt>${esc(f.q)}</dt><dd>${esc(f.a)}</dd>`)
    .join('')}</dl>`

const sources = (items) =>
  `<h2>Sources</h2><ul class="sources">${items.map((s) => `<li>${s}</li>`).join('')}</ul>`

const webApp = (path, name, description, category = 'MultimediaApplication') => ({
  '@type': 'WebApplication',
  '@id': `${SITE.url}${path}#app`,
  name,
  description,
  url: `${SITE.url}${path}`,
  applicationCategory: category,
  operatingSystem: 'Any (runs in the browser)',
  browserRequirements: 'Requires JavaScript',
  isAccessibleForFree: true,
  offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' },
  publisher: { '@id': `${SITE.url}/#organization` },
})

/* ------------------------------------------------------------------------ */
/* /tools                                                                    */
/* ------------------------------------------------------------------------ */

export const TOOLS = [
  {
    path: '/video-aspect-ratio-converter',
    name: 'Video to 9:16 converter',
    blurb: 'Turn a 16:9 video vertical with a blurred background, a crop or black bars. Runs in your browser.',
  },
]

const toolsHub = () => ({
  path: '/tools',
  title: 'Free Tools for Short-Form Video | OpenShorts',
  description:
    'Free short-form video tool with no sign-up: a video to 9:16 converter that runs in your browser.',
  h1: 'Free tools for short-form video',
  lede: 'A small tool that does one job, free and without an account. It comes from the same team as the OpenShorts clip generator.',
  breadcrumb: [{ name: 'Free tools' }],
  published: PUBLISHED,
  updated: PUBLISHED,
  cta: false,
  relatedTitle: 'Also on this site',
  related: ['/auto-clip', '/youtube-automation', '/free-ai-clip-generator'],
  body: `
<div class="tools-grid">
${TOOLS.map((t) => `<a href="${t.path}"><strong>${esc(t.name)}</strong><span>${esc(t.blurb)}</span></a>`).join('\n')}
</div>

<h2>What the tool does, and what it does not</h2>
<p><a href="/video-aspect-ratio-converter">The 9:16 converter</a> works on your
device. The video is never uploaded, which is why it has no queue and no daily
cap. It keeps the whole frame over a blurred copy, crops to fill, or adds black
bars. It does not follow faces: that is what the clip generator is for.</p>

<h2>Where the paid product starts</h2>
<p>If what you want is not one transcript or one converted file but a long video
cut into several vertical clips with subtitles and the speaker kept in frame,
that is <a href="/free-ai-clip-generator">the free AI clip generator</a>: 20 free
minutes a month on OpenShorts Cloud, or unlimited if you self-host the MIT
licensed code. To have every new upload on your channel clipped without opening
anything, see <a href="/auto-clip">auto clip with Autopilot</a>.</p>
`,
  faq: [],
})

/* ------------------------------------------------------------------------ */
/* /video-aspect-ratio-converter                                             */
/* ------------------------------------------------------------------------ */

const verticalTool = `
<section class="tool" id="tool" aria-label="Video to 9:16 converter">
  <label class="drop" id="vc-drop" for="vc-file">
    <strong>Choose a video or drop it here</strong>
    <small id="vc-name">MP4, MOV or WebM. Up to 5 minutes are converted. The file stays on your device.</small>
    <input id="vc-file" type="file" accept="video/*,.mp4,.mov,.m4v,.webm,.mkv" class="sr">
  </label>
  <div class="opts">
    <fieldset>
      <legend>Fill the vertical frame with</legend>
      <div class="modes">
        <label><input type="radio" name="vc-fit" value="blur" checked> Blurred background</label>
        <label><input type="radio" name="vc-fit" value="crop"> Crop to fill</label>
        <label><input type="radio" name="vc-fit" value="bars"> Black bars</label>
      </div>
      <label class="field" id="vc-pos-wrap" for="vc-pos"><span>Crop position (left to right)</span>
        <input id="vc-pos" type="range" min="0" max="100" value="50">
      </label>
    </fieldset>
    <fieldset>
      <legend>Output size</legend>
      <div class="modes">
        <label><input type="radio" name="vc-size" value="1080" checked> 1080x1920</label>
        <label><input type="radio" name="vc-size" value="720"> 720x1280</label>
      </div>
    </fieldset>
  </div>
  <button type="button" id="vc-go" class="btn-primary" disabled>Convert to 9:16</button>
  <div id="vc-progress" class="progress" hidden><span></span></div>
  <div id="vc-status" class="tool-status" role="status" aria-live="polite" hidden></div>
  <div id="vc-result" class="vc-result" hidden>
    <video id="vc-preview" controls playsinline muted></video>
    <div>
      <p id="vc-info" class="tool-hint"></p>
      <p><button type="button" id="vc-download" class="btn-primary">Download</button></p>
      <div class="cta-inline">
        <p>Is someone talking in it? OpenShorts reframes with face tracking so the speaker stays in the frame, and cuts the long video into clips with subtitles.</p>
        <a id="vc-cta-btn" class="btn-primary" href="${SITE.url}/">Try the clip generator</a>
      </div>
    </div>
  </div>
</section>`

const verticalPage = () => ({
  path: '/video-aspect-ratio-converter',
  title: 'Video Aspect Ratio Converter (16:9 to 9:16) | OpenShorts',
  description:
    'Convert a video to 9:16 for TikTok, Reels and Shorts in your browser: blurred background, crop or black bars. Free, no upload, no watermark.',
  h1: 'Video aspect ratio converter: 16:9 to 9:16 in your browser',
  lede: 'Turn a horizontal video into a vertical 9:16 one for TikTok, Instagram Reels and YouTube Shorts. The conversion runs on your device, so nothing is uploaded.',
  breadcrumb: [{ name: 'Free tools', path: '/tools' }, { name: 'Video to 9:16 converter' }],
  published: PUBLISHED,
  updated: PUBLISHED,
  cta: false,
  tool: { entry: 'tool-vertical', html: verticalTool },
  relatedTitle: 'More free tools',
  related: ['/tools', '/youtube-to-shorts-converter', '/free-ai-clip-generator'],
  body: `
<h2>The three ways to fill a vertical frame</h2>
<p>A 16:9 video is 1.78 times wider than it is tall; a 9:16 frame is 0.56. Something
has to give, and each option trades a different thing:</p>
<ul>
<li><strong>Blurred background</strong> keeps the whole picture, centred, over a
blurred and darkened copy of itself. Nothing is cut off, but the video only
fills about a third of the screen height. Good for screen recordings, slides and
wide shots.</li>
<li><strong>Crop to fill</strong> uses the full screen and keeps a vertical
slice of the frame, which you can slide left or right. It cuts away about two
thirds of the width, so it only works when the subject stays in one place.</li>
<li><strong>Black bars</strong> is the plain letterbox: the whole picture, with
the rest of the screen left black.</li>
</ul>
<p>The output is 1080x1920 or 720x1280, as MP4 (H.264) in Chrome, Edge and
Safari, or WebM in browsers that cannot encode H.264. Audio is kept.</p>

<h2>Why it runs in your browser</h2>
<p>Your browser already has a hardware video encoder, and the WebCodecs API lets
a page use it. So the file is read, re-framed and encoded on your machine and
never uploaded: no queue, no watermark, no account. The limits are the ones that
keep a browser tab stable: the first 5 minutes of the video and files up to
2 GB. Keep the tab open while it runs.</p>

<h2>When a fixed crop is not enough</h2>
<p>A fixed crop cannot follow a person who moves, and it cannot show two people
talking at the same time. That is what the
<a href="/youtube-to-shorts-converter">OpenShorts YouTube to Shorts converter</a>
does: it tracks faces with MediaPipe so the speaker stays in the frame, can stack
two people talking in a split screen, and cuts the long video into 3 to 15 clips
with subtitles.</p>


${faqBlock([
  {
    q: 'How do I convert a video to 9:16 for free?',
    a: 'Choose the file above, pick blurred background, crop or black bars, and click Convert. The video is processed in your browser and you download a 1080x1920 or 720x1280 file. There is no sign-up and no watermark.',
  },
  {
    q: 'Is my video uploaded anywhere?',
    a: 'No. The conversion runs on your device with your browser\'s own video encoder. The file never leaves your computer or phone.',
  },
  {
    q: 'Why is there a 5 minute limit?',
    a: 'The finished video is held in the browser\'s memory until you download it, and long 1080p videos can exhaust a tab. Short-form platforms rarely take more than a few minutes anyway.',
  },
  {
    q: 'Which browsers work?',
    a: 'Current versions of Chrome, Edge, Safari and Firefox. The tool needs the WebCodecs API; a browser without it shows a message instead of failing silently.',
  },
])}

${sources([
  '<a href="https://developer.mozilla.org/en-US/docs/Web/API/WebCodecs_API" rel="noopener">MDN: WebCodecs API</a>, the browser encoder this tool uses.',
  `<a href="https://github.com/Vanilagy/mediabunny" rel="noopener">Mediabunny</a>, the open source library that reads and writes the video files. Face tracking in the clip generator: the project source at <a href="${SITE.repo}" rel="noopener">github.com/mutonby/openshorts</a>.`,
])}
`,
  faq: [
    { q: 'How do I convert a video to 9:16 for free?', a: 'Choose the file, pick blurred background, crop or black bars, and click Convert. It runs in your browser with no sign-up and no watermark.' },
    { q: 'Is my video uploaded anywhere?', a: 'No. The conversion runs on your device with your browser\'s own video encoder.' },
    { q: 'Why is there a 5 minute limit?', a: 'The finished video is held in the browser\'s memory until you download it, and long 1080p videos can exhaust a tab.' },
    { q: 'Which browsers work?', a: 'Current versions of Chrome, Edge, Safari and Firefox. The tool needs the WebCodecs API.' },
  ],
  extraNodes: [
    webApp('/video-aspect-ratio-converter', 'Video to 9:16 converter',
      'Convert a horizontal video to vertical 9:16 in the browser with a blurred background, a crop or black bars.'),
  ],
})

export function toolPages() {
  return [toolsHub(), verticalPage()]
}
