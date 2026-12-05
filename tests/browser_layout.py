"""Native browser geometry and keyboard-scroll checks; imports no browser driver."""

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
          scrollLeft: element.scrollLeft, overflowX: getComputedStyle(element).overflowX});
      }
      owners.push({name: 'HEADER', bounds: bounds(header), clientWidth: header.clientWidth,
        scrollWidth: header.scrollWidth, scrollLeft: header.scrollLeft,
        overflowX: getComputedStyle(header).overflowX});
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


def scroll_layout(page):
    """Use actual keyboard scrolling on the native page owner, never JS scroll resets."""
    main = page.get_by_role("main", name="Page content", exact=True)
    before = layout(page)
    main.focus()
    main.press("End")
    page.wait_for_function("""() => {
      const main = document.querySelector('main');
      return main.scrollHeight <= main.clientHeight + 1 ||
        main.scrollTop >= main.scrollHeight - main.clientHeight - 1;
    }""")
    at_end = layout(page)
    bottom = main.evaluate("element => element.scrollTop")
    main.press("Home")
    page.wait_for_function("document.querySelector('main').scrollTop <= 1")
    return {"before": before, "atEnd": at_end, "afterHome": layout(page), "scrolledTo": bottom}


