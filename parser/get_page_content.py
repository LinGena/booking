from utils.db_with_connetcion import Db
from utils.func import *
from utils.get_proxy import get_proxy
import json
import re
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import uuid
import shutil
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError, Playwright
from collections import deque
import random
from threading import Condition
from dotenv import load_dotenv

load_dotenv(override=True)

class ProxyPool:
    def __init__(self, proxy_ids):
        self._cond = Condition()
        self._queue = deque(proxy_ids)

    @classmethod
    def from_proxy_list(cls, proxies: list):
        if not proxies:
            raise Exception("The proxy list is empty.")
        proxy_ids = list(range(len(proxies)))
        random.shuffle(proxy_ids)
        return cls(proxy_ids)

    def acquire(self) -> int:
        with self._cond:
            while not self._queue:
                self._cond.wait()
            return self._queue.popleft()

    def release(self, proxy_id: int):
        with self._cond:
            self._queue.append(proxy_id)
            self._cond.notify()


class ThreadsPageContent(Db):
    def __init__(self, country):
        super().__init__()
        self.country = country

    def run(self):
        rows = self.select(f'SELECT id, url FROM booking_com WHERE status=0 and country="{self.country}"')
        threads_count = int(os.getenv('THREADS_COUNT'))
        if not rows:
            return

        all_proxies = get_proxy()
        proxy_pool = ProxyPool.from_proxy_list(all_proxies)

        batch_size = 1000
        for batch in func_chunk_array(rows, batch_size):
            if not batch:
                continue
            chunk_size = max(1, math.ceil(len(batch) / threads_count))
            max_workers = min(threads_count, len(batch))
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = []
                for chunk in func_chunk_array(batch, chunk_size):
                    futures.append(executor.submit(self.run_thread, chunk, proxy_pool))
                for f in as_completed(futures):
                    try:
                        f.result()
                    except Exception as ex:
                        print(ex)
    
    def run_thread(self, data, proxy_pool: ProxyPool):
        GetPageContent(self.country).run(data, proxy_pool)

    def run_tread(self, data, proxy_pool: ProxyPool):
        return self.run_thread(data, proxy_pool)


class GetPageContent(Db):
    def __init__(self, country):
        super().__init__()
        self.country = country


    def run(self, rows, proxy_pool: ProxyPool):
        proxy_id = proxy_pool.acquire()
        proxy_config = self._build_playwright_proxy(get_proxy(proxy_id))

        profiles_root = "browsers"
        os.makedirs(profiles_root, exist_ok=True)
        self._browser = None
        self._user_data_dir = None
        try:
            with sync_playwright() as p:
                self._start_browser(p, proxy_config, profiles_root)

                for row in rows:
                    row_id, row_url = row[0], row[1]
                    attempts = 0
                    while attempts < 3:
                        attempts += 1
                        try:
                            src = self.get_page_content(row_url)
                            data = self.get_data(src)
                            self.update_data(data, row_id)
                            print('updated', row)
                            break
                        except Exception as ex:
                            print(ex)
                            msg = str(ex).lower()

                            if "playwright page is not initialized" in msg or self._page is None:
                                self._start_browser(p, proxy_config, profiles_root)
                                continue

                            if self._looks_like_proxy_error(msg):
                                try:
                                    proxy_pool.release(proxy_id)
                                except Exception:
                                    pass

                                proxy_id = proxy_pool.acquire()
                                proxy_config = self._build_playwright_proxy(get_proxy(proxy_id))
                                self._start_browser(p, proxy_config, profiles_root)
                                continue

                            break
                if self._browser is not None:
                    self._browser.close()
        finally:
            try:
                if self._browser is not None:
                    self._browser.close()
            except Exception:
                pass
            if self._user_data_dir:
                shutil.rmtree(self._user_data_dir, ignore_errors=True)
            self._page = None
            self._browser = None
            self._user_data_dir = None
            proxy_pool.release(proxy_id)

    def _start_browser(self, playwright: Playwright, proxy_config: dict | None, profiles_root: str) -> None:
        if getattr(self, "_browser", None) is not None:
            try:
                self._browser.close()
            except Exception:
                pass

        if getattr(self, "_user_data_dir", None):
            shutil.rmtree(self._user_data_dir, ignore_errors=True)

        self._user_data_dir = os.path.join(profiles_root, str(uuid.uuid4()))
        self._browser = playwright.chromium.launch_persistent_context(
            user_data_dir=self._user_data_dir,
            headless=True,
            proxy=proxy_config,
            viewport={"width": 1280, "height": 720},
            locale="en-US"
        )
        try:
            pages = self._browser.pages
            if pages:
                for extra in pages[1:]:
                    try:
                        extra.close()
                    except Exception:
                        pass
                self._page = pages[0]
            else:
                self._page = self._browser.new_page()
        except Exception:
            pass

    def _build_playwright_proxy(self, proxy_data: dict):
        proxy_url = proxy_data.get('http') or proxy_data.get('https')
        if not proxy_url:
            return None

        parsed = urlparse(proxy_url)
        if not parsed.scheme:
            parsed = urlparse(f"http://{proxy_url}")

        proxy = {"server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"}
        if parsed.username:
            proxy["username"] = parsed.username
        if parsed.password:
            proxy["password"] = parsed.password
        return proxy

    def _looks_like_proxy_error(self, msg: str) -> bool:
        needles = [
            "proxyerror",
            "unable to connect to proxy",
            "tunnel connection failed",
            "failed to resolve",
            "name or servname provided",
            "proxy",
            "err_tunnel",
            "err_proxy",
        ]
        return any(n in msg for n in needles)

    def update_data(self, data, id):
        filtered_data = {column: value for column, value in data.items() if value not in ("", 0, None)}
        if filtered_data:
            set_columns = ", ".join([f"{column} = %s" for column in filtered_data.keys()])
            set_values = tuple(filtered_data.values())
            condition = f"id = {id}"
            sql = f"UPDATE booking_com SET {set_columns} WHERE {condition}"
            self.insert(sql, set_values)    

    def get_data(self, src: dict) -> dict:
        title = ""
        property_type = ""
        address = ""
        rate = ""
        license_number = ""
        email = ""
        phone = ""
        lat = ""
        lon = ""
        capacity_best = None
        managed_dict = {}

        basic_node = None
        property_id = None
        if isinstance(src, dict):
            for k in src.keys():
                if isinstance(k, str) and k.startswith("Property:") and '"id"' in k:
                    m = re.search(r'"id"\s*:\s*(\d+)', k)
                    if m:
                        property_id = int(m.group(1))
                        break
            if property_id is not None:
                basic_key = f"BasicPropertyData:{property_id}"
                cand = src.get(basic_key)
                if isinstance(cand, dict):
                    basic_node = cand

        stack = [src]
        while stack:
            node = stack.pop()

            if isinstance(node, dict):
                typename = node.get("__typename")

                if basic_node is None and typename == "BasicPropertyData":
                    location = node.get("location")
                    if isinstance(location, dict) and "latitude" in location and "longitude" in location:
                        basic_node = node

                if not property_type and typename == "PropertyType" and "type" in node:
                    property_type = node.get("type") or ""

                if not rate and typename == "PropertyReview":
                    total = node.get("totalScore")
                    if isinstance(total, dict) and "score" in total:
                        rate = total.get("score") or ""

                if not license_number and typename == "LicenseData":
                    numbers = node.get("numbers")
                    if isinstance(numbers, list) and numbers:
                        license_number = numbers[0] or ""

                if not email and "email" in node:
                    val = node.get("email")
                    if val:
                        email = val

                if not phone and "phoneNumber" in node:
                    val = node.get("phoneNumber")
                    if val:
                        phone = val

                occ = node.get("occupancy")
                if isinstance(occ, dict) and occ.get("__typename") == "RTOccupancy":
                    mg = occ.get("maxGuests")
                    if isinstance(mg, (int, float)):
                        capacity_best = (
                            mg if capacity_best is None else max(capacity_best, mg)
                        )

                if not managed_dict:
                    required_keys = [
                        "firstName",
                        "middleName",
                        "lastName",
                        "companyLegalName",
                        "tradeRegisterName",
                        "registrationNumber",
                    ]
                    if any(k in node for k in required_keys) and typename is not None:
                        managed_candidate = {k: node.get(k) for k in required_keys}
                        managed_candidate = {k: v for k, v in managed_candidate.items() if v not in ("", None)}
                        if managed_candidate:
                            managed_dict = managed_candidate

                for v in node.values():
                    stack.append(v)
            elif isinstance(node, list):
                for item in node:
                    stack.append(item)

        if basic_node:
            title = basic_node.get("name") or ""
            location = basic_node.get("location") or {}
            address = location.get("formattedAddress") or location.get("formattedAddressShort") or ""
            lat = location.get("latitude") or ""
            lon = location.get("longitude") or ""

        capacity = capacity_best if capacity_best is not None else ""

        managed = json.dumps(managed_dict, ensure_ascii=False) if managed_dict else ""

        status = 1 if (title and str(title).strip()) else 0

        return {
            "title": title,
            "property_type": property_type,
            "address": address,
            "rate": rate,
            "license_number": license_number,
            "email": email,
            "phone": phone,
            "lat": lat,
            "lon": lon,
            "capacity": capacity,
            "managed": managed,
            "status": status,
        }

    def has_required_location_data(self, node) -> bool:
        if isinstance(node, dict):
            if (
                node.get("__typename") == "Location"
                and "city" in node
                and "latitude" in node
                and "longitude" in node
            ):
                return True
            return any(self.has_required_location_data(v) for v in node.values())
        if isinstance(node, list):
            return any(self.has_required_location_data(i) for i in node)
        return False


    def get_page_content(self, url: str) -> dict:
        if not self._page:
            raise Exception("Playwright page is not initialized")
        self._page.goto(url, wait_until="domcontentloaded", timeout=60000)
        self._page.wait_for_function(
            """
            () => {
                const scripts = Array.from(
                    document.querySelectorAll('script[type="application/json"]')
                );
                return scripts.some((script) => (script.textContent || '').trim().length > 0);
            }
            """,
            timeout=12000
        )

        data_blocks = self._page.evaluate(
            """
            () => {
                const scripts = Array.from(
                    document.querySelectorAll('script[type="application/json"]')
                );
                return scripts
                    .map((script) => script.textContent || '')
                    .filter((data) => data.trim().length > 0);
            }
            """
        )

        selected_root = None
        fallback_root = None
        for data_block in sorted(data_blocks, key=len, reverse=True):
            try:
                parsed = json.loads(data_block)
            except Exception:
                continue
            if not isinstance(parsed, dict):
                continue
            if self.has_required_location_data(parsed):
                selected_root = parsed
                break

            if fallback_root is None:
                fallback_root = parsed

        if selected_root is None:
            selected_root = fallback_root

        if selected_root is None:
            raise Exception("Suitable JSON block not found")

        return selected_root
