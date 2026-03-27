from parser.links_from_sitemap import GetLinksSitemap
from parser.get_page_content import ThreadsPageContent
from parser.into_xls import Generete


def main(): 
    # 1. получаем ссылки с Sitemap
    # GetLinksSitemap().run()

    countries = ['Croatia', 'Spain', 'Germany', 'Portugal', 'France', 'Italy', 'Greece', 'Austria']

    # country = 'Croatia'

    for country in countries:
    # 2. получаем контент со страницы
        ThreadsPageContent(country).run()

    # 3. создаем эксель файл 
    # Generete().run(country)

    
if __name__ == '__main__':
    main()