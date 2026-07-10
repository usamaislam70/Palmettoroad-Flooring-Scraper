import csv
import glob
import json
import logging
import os
from datetime import datetime

import pandas as pd
from scrapy import Spider, Request, signals

input_files = sorted(glob.glob("input/*.csv") + glob.glob("input/*.xls") + glob.glob("input/*.xlsx"))
if not input_files:
    logging.ERROR("\n\ninput folder is empty!\n")


class PalmettoroadFlooringSpider(Spider):
    name = "palmettoroadflooring"
    base_url = 'https://palmettoroadflooring.com/'

    headers = {
        'Referer': 'https://palmettoroadflooring.com/',
        'Upgrade-Insecure-Requests': '1',
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36',
        'sec-ch-ua': '"Google Chrome";v="149", "Chromium";v="149", "Not)A;Brand";v="24"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"Windows"',
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.skipped_other_domain_url_counter = 0
        self.matched_rows = []
        self.product_matched = False
        self.variant_not_match_sku_items = {}
        self.current_scrapped_items = []
        self.spec_fields = set()
        self.categories_skus = []
        self.config = self.read_json_file('input/config.json')
        self.input_filename = self.ensure_csv(input_files[0])
        self.input_rows = self.read_csv_dynamic_header(self.input_filename)
        self.user_input = self.get_input_from_user()
        self.no_results_skus_count = 0
        self.seen_variant_urls = []
        self.data_scrapped_by_sku = False

    def start_requests(self):
        if self.user_input.get('by_sku', ''):
            self.data_scrapped_by_sku = True

        yield Request(url='https://palmettoroadflooring.com/products/', headers=self.headers)

    def parse(self, response, **kwargs):
        product_urls = response.css('.products .woocommerce-LoopProduct-link ::attr(href)').getall()

        for url in product_urls:
            yield Request(url=url, headers=self.headers, callback=self.parse_details, meta={'url':url})

        next_page_url = response.css('.pagination-next ::attr(href)').get('')
        if next_page_url:
            yield Request(url=next_page_url, headers=self.headers)

    def parse_details(self, response):
        if 'https://twentyandoak.com/' in response.url:
            self.logger.info('\nSkipping product due to other domain')
            self.skipped_other_domain_url_counter += 1
            return

        additional_information = {row.css('th ::text').get(''): row.css('td ::text').get('') for row in response.css('#tab-additional_information tr')}
        images = response.css('.woocommerce-product-gallery__image ::attr(href)').getall()

        item = dict()
        item['Product Title'] = response.css('.product_title ::text').get('')
        item['Flooring Type'] = response.css('.trx_type ::text').get('') or response.css('.woocommerce-product-details__short-description p:contains("Flooring Type:") ::text').re_first(':(.*)', '').strip()
        item['SKU'] = response.css('.sku ::text').get('')
        item['Product Category'] = ', '.join(response.css('.posted_in a ::text').getall()).strip()
        item['Tags'] = ', '.join(response.css('.tagged_as a ::text').getall())
        item['Features & Benefits'] = '\n'.join(response.css('.woocommerce-product-details__short-description ul li ::text').getall())
        item.update(additional_information)
        item.update({''.join(tr.css(' ::text').getall()).strip() + ' URL': response.urljoin(tr.css('a ::attr(href)').get('')) for tr in response.css('#tab-description table tr') if tr.css('a ::attr(href)').get('')})
        item['image_urls'] = ', '.join(images)
        item['Image Path'] = ''  # it is set in pipline
        item['Images_URL'] = images
        item['URL'] = response.url

        sku = item.get('SKU')
        sku = sku.replace('/', '__')

        item['Image Path'] = ', '.join(f"images/{sku}_{i}.jpg" for i in range(1, len(images) + 1))

        self.current_scrapped_items.append(item)

        if not self.data_scrapped_by_sku:
            yield item

    def ensure_csv(self, file_path):
        ext = os.path.splitext(file_path)[1].lower()

        if ext in ['.xls', '.xlsx']:
            df = pd.read_excel(file_path)
            csv_folder = "input_csv_temp"
            os.makedirs(csv_folder, exist_ok=True)
            csv_file_path = os.path.join(csv_folder, os.path.splitext(os.path.basename(file_path))[0] + ".csv")
            df.to_csv(csv_file_path, index=False, encoding='utf-8-sig')

            return csv_file_path
        else:
            return file_path

    def read_json_file(self, file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
            return data

        except Exception:
            return {}

    def get_input_from_user(self):
        result = {"by_sku": False, "all_categories": False, "specific_category_url": False}

        while True:
            print('\n\nPalmettoroad Flooring Scraper')
            print("\nWhich type of scraping do you want?\nSelect an option below:")
            print("1. Use an input CSV/Excel file to search SKUs")
            print("2. Scrape All categories products")

            choice = input("\nEnter your choice (1/2): ").strip()

            if choice == "1":
                result["by_sku"] = True
                break
            elif choice == "2":
                result["all_categories"] = True
                break
            else:
                print("\nInvalid choice! Please select 1, 2.\n\n")

        return result

    def read_csv_dynamic_header(self, file_path):
        website_column_name = self.config.get("excel_sku_column_name", '').strip().lower()

        # # trying with multiple encodings one by one
        encodings = ['utf-8', 'latin1', 'cp1252', 'iso-8859-1', 'utf-8-sig']
        for enc in encodings:
            try:
                with open(file_path, newline="", encoding=enc) as f:
                    reader = csv.reader(f)
                    rows = list(reader)
                break
            except UnicodeDecodeError:
                continue

        header_row_index = None

        # Find header row
        for i, row in enumerate(rows):
            normalized_row = [str(cell).strip().lstrip('\ufeff').strip().lower() for cell in row]
            if website_column_name in normalized_row:
                header_row_index = i
                break

        if header_row_index is None:
            raise ValueError(
                f"Header row not found (missing '{website_column_name}' column)"
            )

        # Extract header
        header = [str(col).strip().lstrip('\ufeff').strip() for col in rows[header_row_index]]

        # Extract data rows
        data_rows = rows[header_row_index + 1:]

        # Convert to list of dicts
        records = []
        for index, row in enumerate(data_rows):
            row = row + [""] * (len(header) - len(row))  # pad short rows
            record = dict(zip(header, row))
            record['Index'] = index
            records.append(record)

        return records

    def match_scrapped_products_with_input_tems(self, response):
        client_rows = self.input_rows
        scrapped_rows = self.current_scrapped_items

        for in_row in client_rows:
            input_row_sku = in_row.get('SKU') or in_row.get(self.config.get('excel_sku_column_name'))

            keys = [key for key in in_row.keys()]

            for k in keys:
                in_row[f'input_{k}'] = in_row[k]
                del in_row[k]

            # creating extra rows in between old and new columns
            in_row['.'] = ''
            in_row['..'] = ''
            in_row['...'] = ''

            for scraped_row in scrapped_rows:
                scraped_row_sku = scraped_row.get('SKU')

                if input_row_sku == scraped_row_sku:
                    in_row.update(scraped_row)
                    yield in_row
                    break

            self.matched_rows.append(in_row)

        self.product_matched = True

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        spider = super(PalmettoroadFlooringSpider, cls).from_crawler(crawler, *args, **kwargs)
        crawler.signals.connect(spider.spider_idle, signal=signals.spider_idle)
        return spider

    def spider_idle(self):
        # after every maker complete scraping, then write scraped items into csv file
        if self.data_scrapped_by_sku and not self.product_matched:
            req = Request(url=self.base_url,
                          callback=self.match_scrapped_products_with_input_tems,
                          dont_filter=True,
                          headers=self.headers,
                          meta={'handle_httpstatus_all': True})

            try:
                self.crawler.engine.crawl(req)  # For latest Python version
            except TypeError:
                self.crawler.engine.crawl(req, self)  # For old Python version < 10

    def generate_output(self):
        if self.data_scrapped_by_sku:
            self.current_scrapped_items = self.matched_rows

        if not self.current_scrapped_items:
            self.logger.info("No items scraped")
            return

        if self.data_scrapped_by_sku:
            [item.setdefault("input_Index", item.pop("Index")) if "Index" in item else None for item in
             self.current_scrapped_items]
            self.current_scrapped_items = sorted(self.current_scrapped_items, key=lambda x: int(x["input_Index"]))

        # 🔹 Collect ALL dynamic headers
        headers = []
        for item in self.current_scrapped_items:
            headers.extend(list(item.keys()))

        headers = list(dict.fromkeys(headers))
        headers = [h for h in headers if (h != 'Images_URL' and 'images' != h and h != 'input_Index')]

        filename = f'output/Palmettoroad Flooring Products {datetime.now().strftime("%d%m%Y%H%M")}.csv'
        # to ensure that all  directories are exists
        os.makedirs(os.path.dirname(filename), exist_ok=True)

        with open(filename, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=headers,
                extrasaction="ignore"
            )
            writer.writeheader()

            for item in self.current_scrapped_items:
                writer.writerow({col: item.get(col) for col in headers})

        self.logger.info(f"\n\n\nSaved {len(self.current_scrapped_items)} items to {filename}.\n{self.no_results_skus_count} SKUs have NO results found and added back in that list\n\n")

        self.logger.info(f"\n\nSkip {self.skipped_other_domain_url_counter }product due to out of domain\n")

    def closed(self, reason):
        self.generate_output()
