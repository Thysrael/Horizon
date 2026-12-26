(function () {
  'use strict';

  /** Replace ⭐️ N/10 with a colored badge in h2, h3, and li elements */
  function processScoreBadges() {
    var scoreRe = /⭐️\s*(\d+(?:\.\d+)?)\/10/;
    var targets = document.querySelectorAll('.main-content h2, .main-content h3, .main-content li');
    targets.forEach(function (el) {
      var m = el.innerHTML.match(scoreRe);
      if (!m) return;
      var score = parseFloat(m[1]);
      var tier;
      if (score >= 9) tier = 'high';
      else if (score >= 7) tier = 'good';
      else if (score >= 5) tier = 'mid';
      else tier = 'low';
      el.innerHTML = el.innerHTML.replace(
        scoreRe,
        '<span class="score-badge" data-tier="' + tier + '">' + m[1] + '</span>'
      );
    });
  }

  /** Add semantic classes to tag lines, source lines, and background paragraphs */
  function markSemanticElements() {
    var paragraphs = document.querySelectorAll('.main-content p');
    paragraphs.forEach(function (p) {
      var text = p.textContent.trim();

      // Tag line: starts with Tags, 标签 or الوسوم (bold prefix rendered by Markdown)
      if (/^(Tags|标签|الوسوم)\s*:/.test(text)) {
        p.classList.add('tag-line');
        return;
      }

      // Source line: pattern like "source · site · date"
      if (/^(rss|reddit|github|hackernews|hn|telegram)\s*·/i.test(text)) {
        p.classList.add('source-line');
        return;
      }
    });
  }

  /** Language switcher: one dropdown listing the versions of this page.
   *  The choices come from lang-index.json, which is built from the posts. */
  function setupLanguageSwitcher() {
    var sections = document.querySelectorAll('.lang-section');
    var pageLang = document.querySelector('meta[name="horizon-page-lang"]');
    var indexMeta = document.querySelector('meta[name="horizon-lang-index"]');
    if (!indexMeta || (!sections.length && !pageLang)) return;

    fetch(indexMeta.getAttribute('content'))
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (index) {
        if (index && index.languages) buildLanguageSwitcher(index, sections, pageLang);
      })
      .catch(function () { /* leave the page as it is */ });
  }

  function showSection(sections, code) {
    sections.forEach(function (section) {
      section.classList.toggle('hidden', section.id !== 'lang-' + code);
    });
  }

  function buildLanguageSwitcher(index, sections, pageLang) {
    var choices;
    var current;
    if (sections.length) {
      // Home page: the switcher lists every language that has a published
      // post, and the saved preference picks one of them. Sections without
      // posts stay hidden.
      var posted = {};
      index.posts.forEach(function (row) { posted[row[1]] = true; });
      choices = index.languages.filter(function (lang) { return posted[lang.code]; });
      var saved = null;
      try { saved = localStorage.getItem('horizon-lang'); } catch (e) { /* noop */ }
      current = posted[saved] ? saved : (choices[0] || {}).code;
      if (!current) current = sections[0].id.replace('lang-', '');
      showSection(sections, current);
      if (choices.length < 2) return;
    } else {
      // Digest page: the versions of this date, as the posts give them; the
      // article on screen decides which one is shown.
      var day = pageLang.getAttribute('data-day');
      current = pageLang.getAttribute('content');
      var versions = {};
      index.posts.forEach(function (row) { if (row[0] === day) versions[row[1]] = row[2]; });
      choices = index.languages.filter(function (lang) { return versions[lang.code]; })
        .map(function (lang) { return { code: lang.code, name: lang.name, switcher: lang.switcher, url: versions[lang.code] }; });
      if (choices.length < 2) return;
    }
    if (!choices.some(function (choice) { return choice.code === current; })) current = choices[0].code;

    function find(code) {
      return choices.filter(function (choice) { return choice.code === code; })[0];
    }

    var box = document.createElement('label');
    box.className = 'lang-toggle';
    box.innerHTML =
      '<svg class="lang-globe" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">' +
        '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/>' +
        '<path d="M12 3c2.4 2.5 3.7 5.5 3.7 9s-1.3 6.5-3.7 9c-2.4-2.5-3.7-5.5-3.7-9s1.3-6.5 3.7-9z"/>' +
      '</svg>';

    var select = document.createElement('select');
    select.className = 'lang-select';
    choices.forEach(function (choice) {
      var option = document.createElement('option');
      option.value = choice.code;
      option.textContent = choice.name; // each language in its own script
      select.appendChild(option);
    });
    box.appendChild(select);
    box.insertAdjacentHTML('beforeend',
      '<svg class="lang-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M6 9l6 6 6-6"/></svg>');
    document.body.insertBefore(box, document.body.firstChild);

    function apply(code) {
      var choice = find(code) || choices[0];
      select.value = choice.code;
      select.setAttribute('lang', choice.code);
      select.setAttribute('aria-label', choice.switcher || 'Language');
    }

    select.addEventListener('change', function () {
      var choice = find(select.value);
      if (!choice) return;
      try { localStorage.setItem('horizon-lang', choice.code); } catch (e) { /* noop */ }
      apply(choice.code);
      if (sections.length) {
        showSection(sections, choice.code);
      } else if (choice.url && choice.url !== window.location.pathname) {
        window.location.href = choice.url;
      }
    });

    apply(current);
  }

  document.addEventListener('DOMContentLoaded', function () {
    processScoreBadges();
    markSemanticElements();
    setupLanguageSwitcher();
  });
})();
