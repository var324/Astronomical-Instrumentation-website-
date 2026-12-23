
import json
import os
from datetime import datetime, timezone
from pathlib import Path

output = Path("data/space_news.json")
output.parent.mkdir(parents=True, exist_ok=True)

news = {
    "last_updated": datetime.now(timezone.utc).isoformat(),
    "hot_news": [],
    "continents": {
        "North America": [],
        "South America": [],
        "Europe": [],
        "Africa": [],
        "Asia": [],
        "Oceania": []
    }
}

output.write_text(json.dumps(news, indent=2), encoding="utf-8")

print(f"News data file created: {output}")
print(f"OpenAI API key available: {bool(os.getenv('OPENAI_API_KEY'))}")
