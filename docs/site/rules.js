// The search and the profiles of the list. Without this file the list is whole, and works.
const form = document.querySelector(".find");
const words = form.elements.words;
const found = form.querySelector(".found");
const profiles = [...form.querySelectorAll("[name=profile]")].map((input) => input.value);
const rows = [...document.querySelectorAll(".long li")].map((row) => ({
  row,
  text: row.textContent.toLowerCase(),
  profile: profiles.indexOf(row.dataset.profile),
}));

function show() {
  const wanted = words.value.toLowerCase().split(/\s+/).filter(Boolean);
  const profile = form.elements.profile.value;
  let count = 0;
  for (const { row, text, profile: smallest } of rows) {
    const shown = smallest <= profiles.indexOf(profile) && wanted.every((word) => text.includes(word));
    row.hidden = !shown;
    count += shown;
  }
  for (const section of document.querySelectorAll(".long section")) {
    section.hidden = !section.querySelector("li:not([hidden])");
  }
  if (count === 0) {
    found.textContent = "No rule has these words in this profile. Try one word, or the profile strict.";
  } else {
    found.textContent = count === rows.length ? "" : `${count} of ${rows.length} rules`;
  }

  const query = new URLSearchParams();
  if (wanted.length) query.set("words", words.value.trim());
  if (profile !== profiles.at(-1)) query.set("profile", profile);
  history.replaceState(null, "", query.size ? `?${query}` : location.pathname);
}

const asked = new URLSearchParams(location.search);
words.value = asked.get("words") ?? "";
if (profiles.includes(asked.get("profile"))) form.elements.profile.value = asked.get("profile");
form.hidden = false;
form.addEventListener("input", show);
form.addEventListener("submit", (event) => event.preventDefault());
show();
