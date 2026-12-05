"""Native browser geometry and keyboard-scroll checks; imports no browser driver."""

import json
import time

def layout_snapshot(page):
    return page.evaluate("""() => {
      const main = document.querySelector('main');
      const header = document.querySelector('header');
      const nav = document.querySelector('nav');
      const box = nav?.getBoundingClientRect();
      const bounds = (element) => {
        const rect = element.getBoundingClientRect();
        return {left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom,
          width: rect.width, height: rect.height};
      };
      const name = (element) => element.getAttribute('aria-label') ||
        element.getAttribute('title') || element.innerText?.trim().slice(0, 80) || element.tagName;
      const owners = [];
      for (let element = main; element; element = element.parentElement) {
        owners.push({name: element.tagName, bounds: bounds(element),
          clientWidth: element.clientWidth, scrollWidth: element.scrollWidth,
          scrollLeft: element.scrollLeft, overflowX: getComputedStyle(element).overflowX,
          clientHeight: element.clientHeight, scrollHeight: element.scrollHeight,
          scrollTop: element.scrollTop});
      }
      owners.push({name: 'HEADER', bounds: bounds(header), clientWidth: header.clientWidth,
        scrollWidth: header.scrollWidth, scrollLeft: header.scrollLeft,
        overflowX: getComputedStyle(header).overflowX, clientHeight: header.clientHeight,
        scrollHeight: header.scrollHeight, scrollTop: header.scrollTop});
      const outOfBounds = [];
      const checked = new Set();
      const check = (element) => {
        if (checked.has(element)) return;
        checked.add(element);
        const rect = bounds(element);
        if (!rect.width || !rect.height || getComputedStyle(element).visibility === 'hidden') return;
        // Some native tabs and the timeline intentionally scroll horizontally.
        // Check their viewport, rather than requiring every offscreen tab to be visible.
        for (let parent = element.parentElement; parent && parent !== main;
             parent = parent.parentElement) {
          if (['auto', 'scroll'].includes(getComputedStyle(parent).overflowX) &&
              parent.scrollWidth > parent.clientWidth + 1) {
            check(parent);
            return;
          }
        }
        if (rect.left < -1 || rect.right > innerWidth + 1) {
          outOfBounds.push({name: name(element), tag: element.tagName, ...rect});
        }
      };
      document.querySelectorAll('header button, header a, header [role="group"], main h1, main h2, main h3, main .glass-panel, main button, main input, main select, main textarea, nav a, nav summary').forEach(check);
      return { viewport: innerWidth, page: document.documentElement.scrollWidth,
        main: main.clientWidth, mainScroll: main.scrollWidth,
        windowScrollX: scrollX, owners, outOfBounds,
        nav: box ? {left:box.left,right:box.right,bottom:box.bottom} : null,
        visualViewport: window.visualViewport ? {offsetLeft: visualViewport.offsetLeft,
          pageLeft: visualViewport.pageLeft, width: visualViewport.width, scale: visualViewport.scale} : null };
    }""")


def layout(page):
    result = layout_snapshot(page)
    assert result["page"] <= result["viewport"] + 1, result
    assert result["mainScroll"] <= result["main"] + 1, result
    assert abs(result["windowScrollX"]) <= 1, result
    for owner in result["owners"]:
        assert owner["bounds"]["left"] >= -1, result
        assert owner["bounds"]["right"] <= result["viewport"] + 1, result
        assert abs(owner["scrollLeft"]) <= 1, result
        assert owner["scrollWidth"] <= owner["clientWidth"] + 1, result
    assert not result["outOfBounds"], result
    return result


def scroll_metrics(main):
    return main.evaluate("""element => ({top: element.scrollTop,
      height: element.scrollHeight, viewport: element.clientHeight,
      max: Math.max(0, element.scrollHeight - element.clientHeight)})""")


def observe_keyboard_scroll(main, key):
    """Observe native input/completion without changing event or scroll behavior."""
    return main.evaluate("""(element, key) => {
      element.__tessKeyboardScroll?.stop();
      const controller = new AbortController();
      const options = {capture: true, passive: true, signal: controller.signal};
      const state = {keys: [], scrollEvents: 0, scrollEnds: 0, settled: false, events: []};
      const keyEvents = [];
      const describe = node => node ? {tag: node.tagName || node.nodeName,
        id: node.id || null, label: node.getAttribute?.('aria-label') || null} : null;
      const record = event => {
        const row = {type: event.type, at: performance.now(), top: element.scrollTop};
        state.events.push(row);
        if (state.events.length > 24) state.events.shift();
        return row;
      };
      const onKey = event => {
        if (event.key !== key) return;
        const row = {...record(event), key: event.key, code: event.code,
          trusted: event.isTrusted, owner: event.target === element,
          target: describe(event.target), defaultPrevented: event.defaultPrevented};
        state.keys.push(row);
        keyEvents.push({row, event});
      };
      document.addEventListener('keydown', onKey, options);
      document.addEventListener('keyup', onKey, options);
      element.addEventListener('scroll', event => {
        if (event.target !== element) return;
        state.scrollEvents++; state.settled = false; record(event);
      }, options);
      element.addEventListener('scrollend', event => {
        if (event.target !== element) return;
        state.scrollEnds++; state.settled = true; record(event);
      }, options);
      element.__tessKeyboardScroll = {state, stop: () => controller.abort(),
        snapshot: () => ({...state, supported: 'onscrollend' in element,
          // Read cancellation after dispatch, including later bubbling listeners.
          keys: keyEvents.map(({row, event}) => ({...row, defaultPrevented: event.defaultPrevented})),
          focused: document.activeElement === element, active: describe(document.activeElement),
          documentFocused: document.hasFocus(),
          selection: {type: getSelection()?.type, anchor: describe(getSelection()?.anchorNode)}})};
      return 'onscrollend' in element;
    }""", key)


def keyboard_scroll_snapshot(main):
    return main.evaluate("element => element.__tessKeyboardScroll?.snapshot()")


def stop_keyboard_scroll_observer(main):
    main.evaluate("""element => {
      element.__tessKeyboardScroll?.stop();
      delete element.__tessKeyboardScroll;
    }""")


def scroll_to_edge(page, main, key):
    """Wait for native keyboard completion and the endpoint in the original deadline."""
    deadline = time.monotonic() + 30
    attempts = []
    for _ in range(4):
        previous = scroll_metrics(main)
        # Even a fractional movement needs completion. The one-pixel tolerance
        # belongs only to final geometry acceptance, not this no-motion decision.
        already_at_edge = (previous["top"] >= previous["max"]
                           if key == "End" else previous["top"] <= 0)
        try:
            assert observe_keyboard_scroll(main, key), "Native scrollend is unavailable"
            remaining = max(1, int((deadline - time.monotonic()) * 1000))
            if time.monotonic() >= deadline:
                raise TimeoutError("scroll deadline expired")
            main.press(key, timeout=remaining)
            remaining = max(1, int((deadline - time.monotonic()) * 1000))
            if time.monotonic() >= deadline:
                raise TimeoutError("scroll deadline expired")
            delivered = keyboard_scroll_snapshot(main)
            assert delivered["focused"] and all(
                any(event["type"] == kind and event["key"] == key
                    and event["trusted"] and event["owner"]
                    and not event["defaultPrevented"] for event in delivered["keys"])
                for kind in ("keydown", "keyup")
            ), f"Native key delivery was blocked or misdirected: {json.dumps(delivered)}"
            # A rounded endpoint does not establish that a native keyboard
            # animation has finished. Wait for scrollend before reversing or
            # retrying a moved endpoint. A no-motion key emits no scrollend.
            page.wait_for_function("""({key, previous, waitForEnd}) => {
              const main = document.querySelector('main');
              const observed = main.__tessKeyboardScroll?.state;
              const max = Math.max(0, main.scrollHeight - main.clientHeight);
              const endpointOrExtentChanged =
                (key === 'End' ? main.scrollTop >= max - 1 : main.scrollTop <= 1) ||
                main.scrollHeight !== previous.height || main.clientHeight !== previous.viewport;
              const nativeComplete = !(waitForEnd || observed?.scrollEvents) ||
                (observed?.scrollEnds > 0 && observed.settled);
              return endpointOrExtentChanged && nativeComplete;
            }""", arg={"key": key, "previous": previous,
                       "waitForEnd": not already_at_edge}, timeout=remaining)
            current = scroll_metrics(main)
            observed = keyboard_scroll_snapshot(main)
        except Exception as error:
            evidence = {"before": previous, "current": scroll_metrics(main), "attempts": attempts,
                        "input": keyboard_scroll_snapshot(main)}
            raise AssertionError(f"Native {key} scroll failed: {json.dumps(evidence)}; {error}") from error
        finally:
            stop_keyboard_scroll_observer(main)
        attempts.append({"before": previous, "after": current, "input": observed})
        reached = (current["top"] >= current["max"] - 1
                   if key == "End" else current["top"] <= 1)
        if reached:
            return {"key": key, "metrics": current, "attempts": attempts}
    raise AssertionError(f"Native {key} scroll extent did not settle: {json.dumps(attempts)}")


def scroll_layout(page):
    """Use actual keyboard scrolling on the native page owner, never JS scroll resets."""
    main = page.get_by_role("main", name="Page content", exact=True)
    before = layout(page)
    main.focus()
    end = scroll_to_edge(page, main, "End")
    at_end = layout(page)
    home = scroll_to_edge(page, main, "Home")
    return {"before": before, "atEnd": at_end, "afterHome": layout(page),
            "scrolledTo": end["metrics"]["top"], "end": end, "home": home}


