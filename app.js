"use strict";
const NAMES = { clean: "Clean", short_scrub: "Short scrub", short_dry: "Short dry", cap_touch: "Cap touch" };
const CHECKS = { scrub: "Scrub", dry: "Dry", cap_contact: "Cap contact" };
const WORDS = { seen: "Seen", not_seen: "Not seen", cant_tell: "Can't tell" };
const VERDICTS = { pass: "Met the check", fail: "Missed", cant_tell: "Can't tell" };
const $ = (id) => document.getElementById(id);
const video = $("video"), sound = $("sound");

let data = null, name = null, clip = null, muted = false, queue = [], finished = false, held = null;

const state = (value) => { $("stage").dataset.state = value; };

function say(text) {
  $("caption").replaceChildren(...text.split(" ").flatMap((word, i) => {
    const span = document.createElement("span");
    span.textContent = word;
    span.style.setProperty("--i", i);
    return [span, " "];
  }));
  speak(text);
}

function speak(text) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  if (muted) return;
  const line = new SpeechSynthesisUtterance(text);
  line.lang = "en-US";
  line.rate = 0.92;
  speechSynthesis.speak(line);
}

// lead: start this many seconds before the first mistake, or at 0 if left out.
function choose(next, lead = null) {
  name = next;
  clip = data.clips[name];
  for (const b of $("clips").children) b.setAttribute("aria-pressed", String(b.dataset.clip === name));
  video.src = `videos/${name}.mp4`;
  sound.src = `sounds/${name}.m4a`;
  start(lead);
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  scrollTo({ top: 0, behavior: still ? "auto" : "smooth" });
}

function start(lead = null) {
  if (counting) stopCounting();
  queue = clip.pauses.filter((p) => p.t !== null);
  finished = false;
  held = null;
  $("after").hidden = true;
  $("resume").hidden = true;
  $("next").hidden = true;
  const from = lead !== null && queue.length ? Math.max(0, queue[0].t - lead) : 0;
  if (video.readyState >= 1) video.currentTime = from;
  else video.addEventListener("loadedmetadata", () => { video.currentTime = from; }, { once: true });
  state("playing");
  say(clip.observations ? (from ? "Watch the red cap." : `Replaying the ${NAMES[name].toLowerCase()} clip.`) : "This clip has not been analyzed yet.");
  video.play().catch(() => { $("resume").hidden = false; });
  draw();
}

function skip() {
  const target = queue.length ? queue[0].t - 2.5 : video.duration - 1.5;
  if (target > video.currentTime) video.currentTime = target;
}

const pct = (seconds) => `${Math.max(0, Math.min(100, (seconds / (video.duration || 40)) * 100))}%`;
const lane = (key) => $("lanes").querySelector(`[data-check="${key}"]`);

function setCheck(key, word, missed = false) {
  const b = lane(key).querySelector("b");
  if (b.textContent !== word) b.textContent = word;
  lane(key).classList.toggle("missed", missed);
}

function drawStep(key, s, t) {
  const bar = lane(key).querySelector(".bar"), goal = lane(key).querySelector(".goal");
  const timed = s && s.start_s !== null && s.end_s !== null;
  const begun = timed && t >= s.start_s;
  const secs = begun ? Math.min(t, s.end_s) - s.start_s : 0;
  bar.style.left = timed ? pct(s.start_s) : "0";
  bar.style.width = pct(secs);
  goal.style.visibility = begun ? "visible" : "hidden";
  if (timed) goal.style.left = pct(s.start_s + 15);
  goal.classList.toggle("met", secs >= 15);
  if (!s) return setCheck(key, "No result");
  if (s.status === "cant_tell") return setCheck(key, WORDS.cant_tell);
  if (s.status === "not_seen" || !begun) return setCheck(key, WORDS.not_seen);
  setCheck(key, `Seen, ${t >= s.end_s ? secs : Math.floor(secs)}s`,
    t >= s.end_s && clip.decision?.[key] === "fail");
}

function drawContact(contact, t) {
  const track = lane("cap_contact").querySelector(".track");
  const shown = contact ? contact.contacts.filter((c) => c.time_s !== null && t >= c.time_s) : [];
  if (track.children.length !== shown.length) {
    track.replaceChildren(...shown.map((c) => {
      const mark = document.createElement("i");
      mark.className = "touch";
      mark.style.left = pct(c.time_s);
      return mark;
    }));
  }
  if (!contact) return setCheck("cap_contact", "No result");
  if (contact.status === "cant_tell") return setCheck("cap_contact", WORDS.cant_tell);
  const touched = shown.length > 0 || (contact.status === "seen" && video.ended);
  setCheck("cap_contact", touched ? WORDS.seen : WORDS.not_seen, touched);
}

function draw() {
  if (!clip) return;
  const t = video.currentTime, obs = clip.observations;
  drawStep("scrub", obs?.scrub, t);
  drawStep("dry", obs?.dry, t);
  drawContact(obs?.cap_contact, t);
  if (!obs) { $("step").textContent = "Not analyzed yet"; $("ring").hidden = true; return; }
  drawHud(obs, t);
}

const fillRing = (id, secs) => $(id).querySelector(".fill").setAttribute("stroke-dasharray", `${Math.min(15, secs)} 15`);

// The display in the glasses. While paused on a mistake it keeps showing that mistake.
function drawHud(obs, t) {
  const { scrub, dry } = obs, n = Math.min(Math.floor(t / 0.5), (clip.run?.frames_sent ?? 80) - 1);
  $("frame").textContent = `Frame ${n}, t=${(n * 0.5).toFixed(1)}s`;
  const during = (s) => s.start_s !== null && t >= s.start_s && (s.end_s === null || t < s.end_s);
  let step = "Getting ready", secs = null;
  if (held?.check === "cap_contact") step = "Cap contact";
  else if (held) { step = CHECKS[held.check]; secs = obs[held.check].end_s - obs[held.check].start_s; }
  else if (during(scrub)) { step = "Scrubbing"; secs = t - scrub.start_s; }
  else if (during(dry)) { step = "Drying"; secs = t - dry.start_s; }
  else if (dry.end_s !== null && t >= dry.end_s) step = "After drying";
  else if (scrub.end_s !== null && t >= scrub.end_s) step = "After scrubbing";
  $("step").textContent = step;
  $("hud").classList.toggle("short", held !== null);
  $("ring").hidden = secs === null;
  if (secs !== null) { $("timer").textContent = Math.floor(secs); fillRing("ring", secs); }
}

function tick() {
  if (clip && !video.paused && queue.length && video.currentTime >= queue[0].t) {
    const stop = queue.shift();
    video.pause();
    held = stop;
    state("paused");
    say(stop.say);
    $("resume").hidden = false;
  }
  draw();
  requestAnimationFrame(tick);
}

function finish() {
  if (finished) return;
  finished = true;
  $("resume").hidden = true;
  state("ended");
  const order = Object.keys(NAMES), next = order[(order.indexOf(name) + 1) % order.length];
  $("next").dataset.clip = next;
  $("next").textContent = `Next: ${NAMES[next].toLowerCase()}`;
  $("next").hidden = false;
  draw();
  if (clip.closing) {
    // A mistake with no time could not pause the video, so say it here.
    const late = clip.pauses.filter((p) => p.t === null || queue.includes(p)).map((p) => p.say);
    say([...late, clip.closing].join(" "));
  }
  showResult();
}

function cell(row, tag, text, small, cls) {
  const el = document.createElement(tag);
  if (tag === "th") el.scope = "row";
  const main = document.createElement("span");
  main.textContent = text;
  if (cls) main.className = cls;
  el.append(main);
  if (small) { const s = document.createElement("small"); s.textContent = small; el.append(s); }
  row.append(el);
}

function showResult() {
  const { observations: obs, decision, label, grade, run } = clip;
  $("after").hidden = false;
  $("after-title").textContent = `${NAMES[name]} clip`;
  $("rows").replaceChildren();
  if (!obs) { $("label").textContent = "No saved result for this clip yet."; $("run").textContent = ""; return; }
  for (const key in CHECKS) {
    const o = obs[key], row = document.createElement("tr");
    let seen = WORDS[o.status];
    if (o.start_s != null && o.end_s != null) seen += `, ${o.start_s}s to ${o.end_s}s`;
    if (o.contacts?.length) seen += ": " + o.contacts.map((c) => `${c.touched} at ${c.time_s === null ? "unknown time" : c.time_s + "s"}`).join(", ");
    cell(row, "th", CHECKS[key]);
    cell(row, "td", seen, o.what_i_saw);
    const v = decision ? decision[key] : null;
    cell(row, "td", v ? VERDICTS[v] : "Not decided yet", "", v ? `v-${v}` : "");
    $("rows").append(row);
  }
  if (!label) $("label").textContent = "My label: not filled in yet.";
  else {
    const what = label.expected_result === "pass" ? "no mistake"
      : `${CHECKS[label.expected_failed_check].toLowerCase()} mistake` + (label.mistake_time_s === null ? "" : ` at ${label.mistake_time_s}s`);
    $("label").textContent = `My label: ${what}. ` + (grade ? (grade.correct ? "The result matched." : "The result was wrong.") : "");
  }
  $("run").textContent = run ? `Real API result. Model ${run.model}, request ${run.request_id}, ${run.frames_sent} frames, ` +
    `${(run.input_tokens + run.output_tokens).toLocaleString("en-US")} tokens, ${run.response_seconds}s, about $${run.estimated_cost_usd.toFixed(2)}.` +
    (run.problems.length ? ` Problems: ${run.problems.join("; ")}.` : "") : "";
}

function showScore() {
  const s = data.score;
  if (!s.graded) {
    $("score").textContent = "Not scored yet";
    const done = Object.values(data.clips).filter((c) => c.observations).length;
    $("score-detail").textContent = `Claude has analyzed ${done} of ${s.total} clips. The score appears once I have written down the right answers to compare against.`;
    return;
  }
  const n = (x, one, many) => `${x} ${x === 1 ? one : many}`;
  $("score").textContent = `${s.correct} of ${s.graded} clips correct`;
  $("score-detail").textContent = `${n(s.misses, "missed mistake", "missed mistakes")}, ${n(s.false_alarms, "false alarm", "false alarms")}.` +
    (s.graded < s.total ? ` ${s.total - s.graded} not graded yet.` : "") + " Four short clips are far too few to measure accuracy.";
}

// Totals added up from the saved API runs.
function showTotals() {
  const all = Object.values(data.clips), runs = all.map((c) => c.run).filter(Boolean);
  if (!runs.length) return;
  const sum = (f) => runs.reduce((n, r) => n + f(r), 0);
  const missed = all.reduce((n, c) => n + Object.keys(CHECKS).filter((k) => c.decision?.[k] === "fail").length, 0);
  const items = [
    [sum((r) => r.frames_sent), "frames looked at", String],
    [missed, "missed steps flagged", String, "hot"],
    [sum((r) => r.response_seconds) / runs.length, "seconds per answer, on average", (x) => x.toFixed(1)],
    [data.spent_usd, "spent on Claude, both rounds", (x) => `$${x.toFixed(2)}`],
  ].map(([value, words, show, cls]) => {
    const div = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = words; dd.textContent = show(value); if (cls) dd.className = cls;
    div.append(dt, dd); $("totals").append(div);
    return { value, show, dd };
  });
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  new IntersectionObserver((seen, watcher) => {
    if (!seen[0].isIntersecting) return;
    watcher.disconnect();
    const from = performance.now();
    const step = (now) => {
      const p = Math.min(1, Math.max(0, now - from) / 1100), eased = 1 - (1 - p) ** 3;
      for (const { value, show, dd } of items) dd.textContent = show(Number.isInteger(value) ? Math.round(value * eased) : value * eased);
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }, { threshold: 0.4 }).observe($("totals"));
}

// The practice counter. It only counts time.
let counting = null;
function stopCounting(word = "of 15s") {
  clearInterval(counting);
  counting = null;
  $("modes").disabled = false;
  $("count").textContent = "Start counting";
  $("tryword").textContent = word;
}
function startCounting() {
  const mode = $("modes").querySelector("input:checked").value;
  const steps = mode === "both" ? ["scrub", "dry"] : [mode];
  const words = { scrub: "scrubbing", dry: "drying" };
  let i = 0, began = performance.now();
  video.pause();
  speak(mode === "dry" ? "Start drying. Hold it in the air." : "Start scrubbing.");
  $("modes").disabled = true;
  $("count").textContent = "Stop";
  const show = () => {
    const secs = Math.min(15, (performance.now() - began) / 1000);
    $("trynum").textContent = Math.floor(secs);
    $("tryword").textContent = words[steps[i]];
    fillRing("tryring", secs);
    if (secs < 15) return;
    if (++i < steps.length) { began = performance.now(); speak("That was 15 seconds of scrubbing. Now hold it in the air to dry."); return; }
    stopCounting(`seconds of ${words[steps[i - 1]]}`);
    speak(`That was 15 seconds of ${words[steps[i - 1]]}.`);
  };
  counting = setInterval(show, 100);
  show();
}

// One line per clip, worked out from the saved observations and decisions.
function finding(c) {
  const { observations: o, decision: d } = c;
  if (!o || !d) return ["", "Not analyzed yet"];
  const secs = (s) => s.end_s - s.start_s;
  if (d.scrub === "fail") return [`${secs(o.scrub)} seconds`, " of scrubbing. The goal is 15."];
  if (d.dry === "fail") return [`${secs(o.dry)} seconds`, " of drying. The goal is 15."];
  if (d.cap_contact === "fail") {
    const hit = o.cap_contact.contacts[0];
    if (!hit) return ["The cap touched something", "."];
    const thing = /^(the|a|an) /i.test(hit.touched) ? hit.touched : `the ${hit.touched}`;
    return [`The cap touched ${thing}`, hit.time_s === null ? "." : ` at ${hit.time_s} seconds.`];
  }
  if (d.overall === "cant_tell") return ["", "I can't tell. The view was unclear."];
  return ["", `${secs(o.scrub)} seconds of scrubbing, ${secs(o.dry)} of drying, no cap contact seen.`];
}

function showFindings() {
  for (const key in NAMES) {
    const [bad, rest] = finding(data.clips[key]);
    const b = document.createElement("button"), img = new Image(480, 270), words = document.createElement("span");
    const small = document.createElement("small"), strong = document.createElement("strong"), em = document.createElement("em"), play = document.createElement("span");
    b.className = "finding";
    img.src = `images/${key}.jpg`; img.alt = ""; img.loading = "lazy";
    small.textContent = NAMES[key];
    em.textContent = bad;
    strong.append(em, rest);
    words.append(small, strong);
    play.className = "play"; play.textContent = "Watch";
    b.append(img, words, play);
    b.addEventListener("click", () => choose(key, 4));
    $("findings").append(b);
  }
}

// The walk-through quotes the saved cap touch result, so it always matches the data.
function showHow() {
  const c = data.clips.cap_touch, hit = c.observations?.cap_contact.contacts[0];
  if (!hit || hit.time_s === null) return;
  $("how-frame").textContent = `Frame ${hit.time_s / 0.5}, t=${hit.time_s.toFixed(1)}s`;
  $("how-saw").textContent = hit.what_i_saw;
  if (c.decision) $("how-code").textContent = `cap_contact: "${c.decision.cap_contact}"`;
  const line = c.pauses.find((p) => p.check === "cap_contact");
  if (line) $("how-voice").textContent = line.say;
}

$("resume").addEventListener("click", () => { $("resume").hidden = true; held = null; state("playing"); if ("speechSynthesis" in window) speechSynthesis.cancel(); video.play(); });
$("replay").addEventListener("click", () => start());
$("count").addEventListener("click", () => {
  if (!counting) return startCounting();
  stopCounting();
  if ("speechSynthesis" in window) speechSynthesis.cancel();
});
$("skip").addEventListener("click", skip);
$("next").addEventListener("click", () => choose($("next").dataset.clip, 4));
$("go").addEventListener("click", () => choose("cap_touch", 4));
$("mute").addEventListener("click", () => {
  muted = !muted;
  $("mute").setAttribute("aria-pressed", String(muted));
  $("mute").textContent = muted ? "Unmute sound" : "Mute sound";
  sound.muted = muted;
  if (muted && "speechSynthesis" in window) speechSynthesis.cancel();
});
// The soft scene sounds are a separate file that follows the silent video.
const follow = () => { if (Math.abs(sound.currentTime - video.currentTime) > 0.12) sound.currentTime = video.currentTime; };
video.addEventListener("playing", () => { follow(); sound.play().catch(() => {}); });
video.addEventListener("seeked", follow);
for (const e of ["pause", "waiting", "ended"]) video.addEventListener(e, () => sound.pause());
setInterval(() => {
  if (video.paused) return;
  follow();
  // Quieter while the voice is talking. Phones may ignore this.
  sound.volume = "speechSynthesis" in window && speechSynthesis.speaking ? 0.35 : 0.9;
}, 500);
video.addEventListener("ended", finish);

fetch("data.json").then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then((d) => {
  data = d;
  for (const key in NAMES) {
    const b = document.createElement("button");
    b.dataset.clip = key;
    const img = new Image(480, 270);
    img.src = `images/${key}.jpg`;
    img.alt = "";
    b.append(img, NAMES[key]);
    b.setAttribute("aria-pressed", "false");
    b.addEventListener("click", () => choose(key));
    $("clips").append(b);
  }
  showScore();
  showHow();
  showFindings();
  showTotals();
  $("go").disabled = false;
  requestAnimationFrame(tick);
}).catch(() => { $("caption").textContent = "The saved results could not be loaded. Please refresh the page."; });
