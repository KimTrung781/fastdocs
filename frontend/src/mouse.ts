/** What a browser does with the mouse does not always suit an app. Called once, at the start. */
export function setUpMouse() {
  keepClicks();
  ignoreStraySecondClicks();
  ignoreSideButtons();
}

/**
 * Keeps a click from getting lost.
 *
 * A browser only counts a click when the button is still under the mouse at the moment the mouse is released. Leaving a
 * box can make a message appear just then (about a mistyped day, say) and push the button away: the person clicks
 * "Create project" and nothing happens. If the mouse itself stayed where it was, the button still gets its click.
 */
function keepClicks() {
  let pressed: { button: HTMLElement; x: number; y: number } | null = null;

  window.addEventListener(
    "pointerdown",
    (e) => {
      const button = e.button === 0 && e.target instanceof Element ? e.target.closest<HTMLElement>("button, a[href]") : null;
      pressed = button && { button, x: e.clientX, y: e.clientY };
    },
    true,
  );

  window.addEventListener(
    "pointerup",
    (e) => {
      const was = pressed;
      pressed = null;
      if (!was?.button.isConnected || was.button.contains(e.target as Node)) return; // the browser handles this one
      const moved = Math.hypot(e.clientX - was.x, e.clientY - was.y);
      if (moved < 5) was.button.click(); // further: they moved off the button on purpose
    },
    true,
  );
}

/**
 * Many people double-click everything. If the first click opens, closes or removes something, the second one lands on
 * what is in its place by then: a window that was just opened closes again, or two items are deleted instead of one.
 * The browser only counts further clicks at the same spot, so a second click on something else can only be this.
 */
function ignoreStraySecondClicks() {
  const what = (e: MouseEvent) => (e.target instanceof Element && e.target.closest("button, a, input, select, textarea, label")) || e.target;
  let first: EventTarget | null = null;
  let stray = false;

  window.addEventListener(
    "mousedown",
    (e) => {
      if (e.detail < 2) first = what(e);
      stray = e.detail > 1 && what(e) !== first;
      if (stray) {
        e.preventDefault();
        e.stopPropagation();
      }
    },
    true,
  );
  window.addEventListener(
    "click",
    (e) => {
      if (!stray || e.detail < 2) return;
      e.preventDefault();
      e.stopPropagation();
    },
    true,
  );
}

/** Many mice have buttons on the side for "back" and "forward". Here that would throw away what is being typed. */
function ignoreSideButtons() {
  window.addEventListener(
    "mouseup",
    (e) => {
      if (e.button > 2) e.preventDefault();
    },
    true,
  );
}
