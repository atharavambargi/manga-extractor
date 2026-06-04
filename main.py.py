import requests
import re
import json
import os
import time
import mysql.connector

from bs4 import BeautifulSoup
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

# =========================================================
# CONFIG
# =========================================================

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://hentaifox.com/"
}

BASE_URL = "https://hentaifox.com"

START_PAGE = 7500
END_PAGE = 1

MYSQL_CONFIG = {
    "host": "195.35.59.93",
    "user": "u697019405_devsena",
    "password": "Gm7ksQ^I>&",
    "database": "u697019405_thedarksecret",
    "port": 3306
}

# =========================================================
# PATHS
# =========================================================

BASE_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

DATA_DIR = os.path.join(
    BASE_DIR,
    "extracted_data"
)

SQL_DIR = os.path.join(
    BASE_DIR,
    "extracted_sql"
)

LOG_FILE = os.path.join(
    BASE_DIR,
    "extraction_log.json"
)

STATUS_FILE = os.path.join(
    BASE_DIR,
    "current_status.json"
)

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(SQL_DIR, exist_ok=True)

# =========================================================
# IMAGE FILTER
# =========================================================

IMAGE_EXT_RE = re.compile(
    r'\.(jpg|jpeg|png|webp)(\?|$)',
    re.I
)

# =========================================================
# HELPERS
# =========================================================

def safe_filename(name):

    return re.sub(
        r'[^\w\-_.]',
        '_',
        name
    )

def create_slug(title):

    slug = title.lower()

    slug = re.sub(
        r'[^a-z0-9]+',
        '-',
        slug
    )

    return slug.strip('-')

def sql_escape(text):

    if text is None:
        return ""

    return str(text).replace(
        "'",
        "''"
    )

# =========================================================
# VALID IMAGE
# =========================================================

def is_valid_image(url):

    lower = url.lower()

    blocked = [
        "thumb.jpg",
        "cover.jpg",
        "logo",
        "avatar",
        "icon",
        "widget",
        "whos.amung.us",
        "amung.us"
    ]

    for b in blocked:

        if b in lower:
            return False

    if not IMAGE_EXT_RE.search(lower):
        return False

    return True

# =========================================================
# EXTRACT GALLERY URLS
# =========================================================

def extract_gallery_urls(page_url):

    print(f"\n🔍 Scanning: {page_url}")

    r = requests.get(
        page_url,
        headers=HEADERS,
        timeout=30
    )

    soup = BeautifulSoup(
        r.text,
        "html.parser"
    )

    urls = set()

    for a in soup.select(
        'div.thumb a[href^="/gallery/"]'
    ):

        href = a.get("href")

        if href:

            urls.add(
                urljoin(BASE_URL, href)
            )

    print(
        f"📚 Galleries: {len(urls)}"
    )

    return sorted(urls)

# =========================================================
# METADATA
# =========================================================

def get_gallery_metadata(soup, gallery_url):

    title = "Unknown"

    title_tag = soup.select_one("h1")

    if title_tag:

        title = title_tag.get_text(
            strip=True
        )

    slug = create_slug(title)

    genres = []

    for tag in soup.select(
        'a[href*="/tag/"]'
    ):

        txt = tag.get_text(
            strip=True
        )

        txt = re.sub(
            r'\d+',
            '',
            txt
        ).strip()

        if txt and txt not in genres:

            genres.append(txt)

    if not genres:

        genres = ["Unknown"]

    cover_image = "N/A"

    cover = soup.select_one(
        ".cover img"
    )

    if cover:

        src = (
            cover.get("data-src")
            or cover.get("src")
        )

        if src:

            cover_image = urljoin(
                gallery_url,
                src
            )

    return {
        "title": title,
        "slug": slug,
        "description": f"{title} is a manga series available to read online with multiple chapters, genres, and artwork.",
        "genres": genres,
        "category": genres[0],
        "cover_image": cover_image,
        "status": "completed"
    }

# =========================================================
# EXTRACT GALLERY
# =========================================================

def extract_gallery_data(url, session):

    try:

        print(f"\n📘 Processing: {url}")

        r = session.get(
            url,
            headers=HEADERS,
            timeout=30
        )

        soup = BeautifulSoup(
            r.text,
            "html.parser"
        )

        metadata = get_gallery_metadata(
            soup,
            url
        )

        image_urls = []

        for img in soup.find_all("img"):

            src = (
                img.get("data-src")
                or img.get("data-original")
                or img.get("src")
            )

            if not src:
                continue

            full = urljoin(
                url,
                src
            )

            if not is_valid_image(full):
                continue

            image_urls.append(full)

        image_urls = list(
            dict.fromkeys(image_urls)
        )

        metadata["chapters_images"] = [
            {
                "chapter_number": 1.0,
                "chapter_name": "Chapter 1",
                "image_urls": image_urls
            }
        ]

        print(
            f"✔ Pages: {len(image_urls)}"
        )

        return metadata

    except Exception as e:

        print(
            f"❌ ERROR: {e}"
        )

        return None

# =========================================================
# SAVE JSON
# =========================================================

def save_json(data):

    path = os.path.join(
        DATA_DIR,
        safe_filename(data["title"]) + ".json"
    )

    with open(
        path,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            data,
            f,
            indent=4,
            ensure_ascii=False
        )

# =========================================================
# SAVE SQL
# =========================================================

def save_sql(data):

    sql_path = os.path.join(
        SQL_DIR,
        safe_filename(data["title"]) + ".sql"
    )

    lines = []

    # =====================================================
    # MANGA
    # =====================================================

    lines.append("-- Insert into mangas")

    lines.append(
        "INSERT IGNORE INTO mangas "
        "(title, slug, cover_image, category, description, status, views)"
    )

    lines.append("VALUES")

    lines.append("(")

    lines.append(
        f"'{sql_escape(data['title'])}',"
    )

    lines.append(
        f"'{sql_escape(data['slug'])}',"
    )

    lines.append(
        f"'{sql_escape(data['cover_image'])}',"
    )

    lines.append(
        f"'{sql_escape(data['category'])}',"
    )

    lines.append(
        f"'{sql_escape(data['description'])}',"
    )

    lines.append(
        f"'{sql_escape(data['status'])}',"
    )

    lines.append("0")

    lines.append(");")

    lines.append("")

    # =====================================================
    # GET MANGA ID
    # =====================================================

    lines.append(
        f"SET @manga_id = (SELECT id FROM mangas WHERE slug='{sql_escape(data['slug'])}' LIMIT 1);"
    )

    lines.append("")

    # =====================================================
    # CHAPTER
    # =====================================================

    lines.append("-- Insert into chapters")

    lines.append(
        "INSERT IGNORE INTO chapters "
        "(manga_id, chapter_number, chapter_name, is_published)"
    )

    lines.append(
        "VALUES (@manga_id, 1.00, 'Chapter 1', 1);"
    )

    lines.append("")

    # =====================================================
    # GET CHAPTER ID
    # =====================================================

    lines.append(
        "SET @chapter_id = (SELECT id FROM chapters WHERE manga_id=@manga_id LIMIT 1);"
    )

    lines.append("")

    # =====================================================
    # CHAPTER IMAGES
    # =====================================================

    lines.append("-- Insert into chapter_images")

    lines.append(
        "INSERT IGNORE INTO chapter_images "
        "(chapter_id, image_url, page_number)"
    )

    lines.append("VALUES")

    values = []

    page = 1

    for ch in data["chapters_images"]:

        for img in ch["image_urls"]:

            values.append(
                f"(@chapter_id, '{sql_escape(img)}', {page})"
            )

            page += 1

    lines.append(
        ",\n".join(values)
    )

    lines.append(";")

    with open(
        sql_path,
        "w",
        encoding="utf-8"
    ) as f:

        f.write(
            "\n".join(lines)
        )

    print(f"💾 SQL Saved: {sql_path}")

    return sql_path

# =========================================================
# MYSQL UPLOAD
# =========================================================

def upload_sql(sql_file):

    connection = None
    cursor = None

    try:

        print(f"🚀 Uploading: {sql_file}")

        connection = mysql.connector.connect(
            host=MYSQL_CONFIG["host"],
            user=MYSQL_CONFIG["user"],
            password=MYSQL_CONFIG["password"],
            database=MYSQL_CONFIG["database"],
            port=MYSQL_CONFIG["port"],
            autocommit=False
        )

        cursor = connection.cursor()

        with open(
            sql_file,
            "r",
            encoding="utf-8"
        ) as f:

            sql_script = f.read()

        statements = sql_script.split(";")

        executed = 0

        for statement in statements:

            statement = statement.strip()

            if not statement:
                continue

            try:

                cursor.execute(statement)

                executed += 1

            except Exception as e:

                print(
                    f"\n❌ SQL ERROR:\n{e}"
                )

                print(
                    f"\n⚠ Failed Statement:\n{statement[:500]}"
                )

        connection.commit()

        print(
            f"✅ Upload Success ({executed} statements)"
        )

        return True

    except Exception as e:

        print(
            f"\n❌ MYSQL CONNECTION ERROR:\n{e}"
        )

        return False

    finally:

        try:

            if cursor:
                cursor.close()

            if connection:
                connection.close()

        except:
            pass

# =========================================================
# MAIN
# =========================================================

def main():

    extraction_log = {}

    # =====================================================
    # LOAD LOG
    # =====================================================

    if os.path.exists(LOG_FILE):

        try:

            with open(
                LOG_FILE,
                "r",
                encoding="utf-8"
            ) as f:

                extraction_log = json.load(f)

        except:
            pass

    # =====================================================
    # RESUME PAGE
    # =====================================================

    start_page = START_PAGE

    if os.path.exists(STATUS_FILE):

        try:

            with open(
                STATUS_FILE,
                "r",
                encoding="utf-8"
            ) as f:

                status = json.load(f)

                start_page = status.get(
                    "current_page",
                    START_PAGE
                )

        except:
            pass

    # =====================================================
    # PAGE LOOP
    # =====================================================

    for current_page in range(
        start_page,
        END_PAGE - 1,
        -1
    ):

        with open(
            STATUS_FILE,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                {
                    "current_page": current_page,
                    "updated": time.strftime(
                        "%Y-%m-%d %H:%M:%S"
                    )
                },
                f,
                indent=4
            )

        page_url = (
            f"https://hentaifox.com/pag/{current_page}/"
        )

        print(
            f"\n🌐 PAGE {current_page}"
        )

        try:

            gallery_urls = extract_gallery_urls(
                page_url
            )

            # =================================================
            # THREADS
            # =================================================

            with ThreadPoolExecutor(
                max_workers=3
            ) as exe:

                with requests.Session() as session:

                    futures = [

                        exe.submit(
                            extract_gallery_data,
                            url,
                            session
                        )

                        for url in gallery_urls
                    ]

                    for future in as_completed(
                        futures
                    ):

                        data = future.result()

                        if not data:
                            continue

                        title = data["title"]

                        # =====================================
                        # SKIP COMPLETED
                        # =====================================

                        if title in extraction_log:

                            if extraction_log[
                                title
                            ]["status"] == "completed":

                                print(
                                    f"⏩ Skip: {title}"
                                )

                                continue

                        # =====================================
                        # SAVE FILES
                        # =====================================

                        save_json(data)

                        sql_file = save_sql(data)

                        # =====================================
                        # MYSQL UPLOAD
                        # =====================================

                        uploaded = upload_sql(
                            sql_file
                        )

                        total = 0

                        for ch in data[
                            "chapters_images"
                        ]:

                            total += len(
                                ch["image_urls"]
                            )

                        # =====================================
                        # UPDATE LOG
                        # =====================================

                        extraction_log[title] = {
                            "episodes_synced": total,
                            "total": total,
                            "status": (
                                "completed"
                                if uploaded
                                else "failed"
                            ),
                            "last_update": datetime.now().strftime(
                                "%Y-%m-%d %H:%M:%S"
                            )
                        }

                        with open(
                            LOG_FILE,
                            "w",
                            encoding="utf-8"
                        ) as f:

                            json.dump(
                                extraction_log,
                                f,
                                indent=4,
                                ensure_ascii=False
                            )

        except Exception as e:

            print(
                f"\n❌ PAGE ERROR:\n{e}"
            )

# =========================================================
# RUN
# =========================================================

if __name__ == "__main__":
    main()