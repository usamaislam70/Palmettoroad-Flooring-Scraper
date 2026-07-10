# Define your item pipelines here
#
# Don't forget to add your pipeline to the ITEM_PIPELINES setting
# See: https://docs.scrapy.org/en/latest/topics/item-pipeline.html


# useful for handling different item types with a single interface
headers = {
        'Referer': 'https://azalealaneflooring.com/shop/',
        'Upgrade-Insecure-Requests': '1',
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36',
        'sec-ch-ua': '"Google Chrome";v="149", "Chromium";v="149", "Not)A;Brand";v="24"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"Windows"',
    }

from scrapy import Request
from scrapy.pipelines.images import ImagesPipeline


class PalmettoroadFlooringPipeline(ImagesPipeline):
    def get_media_requests(self, item, info):
        for index, image_url in enumerate(item["Images_URL"], start=1):
            try:
                yield Request(image_url, meta={'index': index}, dont_filter=True, headers=headers)
            except:
                pass

    def file_path(self, request, response=None, info=None, *, item=None):
        sku = item.get('SKU', '') or item.get('input_SKU', '') or ''
        sku = sku.replace('/', '__')

        index = request.meta['index']
        filename = f'{sku}_{index}.jpg'

        return filename


class PalmettoroadFlooringPipeline2:
    def process_item(self, item, spider):
        item['Image Path'] = ', '.join([f"images/{img.get('path')}" for img in item.get('images', [])])

        try:
            item.pop('images')
            item.pop('Images_URL')
        except:
            pass

        return item
