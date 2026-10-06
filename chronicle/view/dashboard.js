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
