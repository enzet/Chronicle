// Opens collapsed sections when following a link to an element inside them.
function revealHash() {
  var id = decodeURIComponent(location.hash.slice(1));
  var target = id && document.getElementById(id);
  if (!target) return;
  for (var e = target.parentElement; e; e = e.parentElement) {
    if (e.tagName === "DETAILS") e.open = true;
  }
  target.scrollIntoView({block: "center"});
}
window.addEventListener("hashchange", revealHash);
revealHash();


// Shows the longest label that fits each language bar segment.
function fitSegmentLabels() {
  document.querySelectorAll(".services [data-long]").forEach(function (label) {
    var available = label.parentElement.getBoundingClientRect().width;
    var options = [label.dataset.long, label.dataset.short, ""];
    // Measure the natural width of the label with its paddings.
    label.style.display = "inline-block";
    for (var i = 0; i < options.length; i++) {
      label.textContent = options[i];
      if (label.getBoundingClientRect().width <= available) break;
    }
    label.style.display = "";
  });
}
window.addEventListener("resize", fitSegmentLabels);
// Collapsed segments have no width, fit their labels when they are shown.
document.querySelectorAll("details").forEach(function (details) {
  details.addEventListener("toggle", fitSegmentLabels);
});
fitSegmentLabels();
