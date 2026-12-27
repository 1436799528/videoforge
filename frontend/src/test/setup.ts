import "@testing-library/jest-dom/vitest";

// jsdom does not implement media playback; stub it so <audio>/<video> don't explode.
window.HTMLMediaElement.prototype.play = () => Promise.resolve();
window.HTMLMediaElement.prototype.pause = () => undefined;
