import os
import re

backend_dir = r"f:\Projects\test\linkedin-retriver\backend"
app_dir = os.path.join(backend_dir, "app")
os.makedirs(app_dir, exist_ok=True)
with open(os.path.join(app_dir, "__init__.py"), "w") as f: f.write("")

routes_dir = os.path.join(app_dir, "routes")
os.makedirs(routes_dir, exist_ok=True)

files = ["main.py", "models.py", "pipeline.py", "parser.py", "session.py", "contact_enricher.py"]

for fname in files:
    src = os.path.join(backend_dir, fname)
    if not os.path.exists(src):
        continue
    with open(src, "r", encoding="utf-8") as f:
        content = f.read()
    
    content = re.sub(r'from (models|pipeline|parser|session|contact_enricher)\b', r'from app.\1', content)
    
    dst = os.path.join(app_dir, fname)
    with open(dst, "w", encoding="utf-8") as f:
        f.write(content)
    
    try:
        os.remove(src)
    except:
        pass
