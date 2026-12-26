---
layout: default
title: Home
---

# Horizon

{% comment %}
  One section per language that has published posts, in the order of
  _data/languages.yml. Adding a language there adds its section text; a
  language with posts but no entry there is listed after them, by its code.
{% endcomment %}
{% assign groups = site.posts | group_by: "lang" %}
{% assign posted = site.posts | map: "lang" | compact | uniq %}
{% assign known = site.data.languages | map: "code" %}
{% for lang in site.data.languages %}
{% unless posted contains lang.code or posted.size == 0 and forloop.first %}{% continue %}{% endunless %}
{% assign group = groups | where: "name", lang.code | first %}
{% include home-section.html code=lang.code meta=lang posts=group.items %}
{% endfor %}
{% for group in groups %}
{% unless group.name == empty or known contains group.name %}
{% include home-section.html code=group.name posts=group.items %}
{% endunless %}
{% endfor %}
