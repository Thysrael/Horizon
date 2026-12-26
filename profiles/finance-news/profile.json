{
  "id": "finance-news",
  "name": "Financial News",
  "display_names": {
    "zh": "财经新闻",
    "ru": "Финансовые новости",
    "ar": "الأخبار المالية",
    "fr": "Actualités financières"
  },
  "match": "match.md",
  "analysis": "analysis.md",
  "content": {
    "analysis_max_chars": 4000,
    "enrichment_max_chars": 8000,
    "sampling": "prefix"
  },
  "enrichment": {
    "prompt": "enrichment.md",
    "blocks": [
      {
        "id": "summary",
        "type": "section",
        "tools": [],
        "primary": true
      },
      {
        "id": "background",
        "type": "section",
        "tools": ["web_search"]
      },
      {
        "id": "impact",
        "type": "section",
        "tools": ["web_search"],
        "optional": true
      }
    ]
  }
}
