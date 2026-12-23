import { useEffect } from "react";

export function useGlobalTooltips() {
  useEffect(() => {
    const tooltip = document.createElement("div");
    tooltip.className = "global-tooltip";
    tooltip.setAttribute("role", "tooltip");
    document.body.appendChild(tooltip);
    let activeTarget = null;
    let activeTitle = "";

    function restoreTarget() {
      if (activeTarget && activeTitle) activeTarget.setAttribute("title", activeTitle);
      activeTarget = null;
      activeTitle = "";
    }

    function hide() {
      tooltip.classList.remove("visible");
      restoreTarget();
    }

    function position(target) {
      const rect = target.getBoundingClientRect();
      const width = tooltip.offsetWidth;
      const height = tooltip.offsetHeight;
      const left = Math.max(8, Math.min(
        rect.left + rect.width / 2 - width / 2,
        window.innerWidth - width - 8,
      ));
      let top = rect.top - height - 8;
      if (top < 8) top = rect.bottom + 8;
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;
    }

    function show(event) {
      const eventTarget = event.target;
      if (!(eventTarget instanceof Element)) return;
      if (activeTarget && activeTarget.contains(eventTarget)) {
        position(activeTarget);
        return;
      }
      const target = eventTarget.closest("[title], button[aria-label], .icon-button[aria-label]");
      if (!target) {
        if (activeTarget) hide();
        return;
      }
      const text = target.getAttribute("title") || target.getAttribute("aria-label");
      if (!text) return;
      if (activeTarget === target) {
        position(target);
        return;
      }
      restoreTarget();
      activeTarget = target;
      activeTitle = target.getAttribute("title") || "";
      if (activeTitle) target.removeAttribute("title");
      tooltip.textContent = text;
      tooltip.classList.add("visible");
      position(target);
    }

    function hideFrom(event) {
      if (!activeTarget) return;
      const related = event.relatedTarget;
      if (related instanceof Node && activeTarget.contains(related)) return;
      hide();
    }

    function keydown(event) {
      if (event.key === "Escape") hide();
    }

    document.addEventListener("mouseover", show);
    document.addEventListener("mouseout", hideFrom);
    document.addEventListener("focusin", show);
    document.addEventListener("focusout", hideFrom);
    document.addEventListener("keydown", keydown);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      hide();
      tooltip.remove();
      document.removeEventListener("mouseover", show);
      document.removeEventListener("mouseout", hideFrom);
      document.removeEventListener("focusin", show);
      document.removeEventListener("focusout", hideFrom);
      document.removeEventListener("keydown", keydown);
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("resize", hide);
    };
  }, []);
}
