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
{% assign known = site.data.languages | map: "code" %}
{% for lang in site.data.languages %}
{% assign group = groups | where: "name", lang.code | first %}
{% if group %}
{% include home-section.html code=lang.code meta=lang posts=group.items %}
{% endif %}
{% endfor %}
{% for group in groups %}
{% unless known contains group.name %}
{% include home-section.html code=group.name posts=group.items %}
{% endunless %}
{% endfor %}
