import requests
from utils.db_with_connetcion import Db
import gzip
from io import BytesIO
from utils.func import *
from bs4 import BeautifulSoup


class GetLinksSitemap(Db):
    def __init__(self):
        super().__init__()
        self.country_codes = {
            '/es/': 'Spain',
            '/hr/': 'Croatia',
            '/de/': 'Germany',
            '/fr/': 'France',
            '/gr/': 'Greece',
            '/it/': 'Italy',
            '/pt/': 'Portugal',
            '/at/': 'Austria',
        }

    def run(self):
        for sitemap_link in self.get_sitemap_index_links():
            if 'booking.com/sitembk-hotel-ru.' in sitemap_link:
                try:
                    print('----', sitemap_link)
                    self.get_sitemap(sitemap_link)
                except Exception as ex:
                    print(ex)

    def get_sitemap_index_links(self) -> list:
        index_url = 'https://www.booking.com/sitembk-hotel-index.xml'
        response = requests.get(index_url, timeout=30)
        response.raise_for_status()

        soup = BeautifulSoup(response.content, 'xml')
        loc_tags = soup.find_all('loc')
        return [loc.get_text(strip=True) for loc in loc_tags if loc.get_text(strip=True)]
        
        
    def get_sitemap(self, link):
        response = requests.get(link, timeout=30)
        response.raise_for_status()
        with gzip.GzipFile(fileobj=BytesIO(response.content)) as gzipped_file:
            content = gzipped_file.read()
        soup = BeautifulSoup(content, 'xml')
        loc_tags = soup.find_all('loc')
        loc_urls = [loc.get_text() for loc in loc_tags]
        for url in loc_urls:
            matched_country = None
            for country_code, country_name in self.country_codes.items():
                if country_code in url:
                    matched_country = country_name
                    break

            if not matched_country:
                continue

            link_replace = str(url).split('.')[-2]
            link = str(url).replace(f'.{link_replace}.','.')
            row = self.select(f"SELECT COUNT(*) FROM booking_com WHERE url='{link}' LIMIT 1")
            if row[0][0] == 0:
                self.insert("INSERT INTO booking_com (url, country) VALUES (%s, %s)", (link, matched_country))
                print(link)


