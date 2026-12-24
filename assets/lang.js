// Dil: önce adres (?lang=en), sonra önceki seçim, sonra tarayıcı dili. Varsayılan İngilizce, Türkçe tarayıcıda Türkçe.
(function () {
  var q = new URLSearchParams(location.search).get('lang');
  var saved = null;
  try { saved = localStorage.getItem('dayisnow-lang'); } catch (e) {}
  var nav = (navigator.language || 'en').toLowerCase().indexOf('tr') === 0 ? 'tr' : 'en';
  var lang = (q === 'tr' || q === 'en') ? q : (saved || nav);
  function apply(l) {
    lang = l;
    document.documentElement.className = document.documentElement.className.replace(/\bl-(tr|en)\b/g, '') + ' l-' + l;
    document.documentElement.lang = l;
    try { localStorage.setItem('dayisnow-lang', l); } catch (e) {}
    document.dispatchEvent(new CustomEvent('langchange', {detail: l}));
  }
  apply(lang);
  window.dayLang = function () { return lang; };
  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.lang').forEach(function (b) {
      b.addEventListener('click', function () { apply(lang === 'tr' ? 'en' : 'tr'); });
    });
  });
})();
