"""Recorded search vocabulary for a discovery sample, not a sampling frame."""
import random


def beauty_queries():
    broad = ['beauty', 'makeup', 'skin care', 'skincare routine', 'beauty salon',
             'hair salon', 'hairstyles', 'haircut', 'hair color', 'nail art',
             'manicure', 'pedicure', 'makeup tutorial', 'virtual makeup',
             'beauty camera', 'face makeup', 'skin analysis', 'cosmetics',
             'beauty products', 'salon booking', 'barber shop', 'barber booking',
             'eyebrow shaping', 'eyelash extensions', 'lipstick', 'foundation',
             'perfume', 'fragrance', 'hair care', 'curly hair', 'braids',
             'bridal makeup', 'mehndi designs', 'henna', 'beard styles',
             'skin tracker', 'acne tracker', 'cosmetic ingredients', 'beauty tips',
             'nail salon', 'beauty professional', 'esthetician', 'spa booking',
             'face yoga', 'color analysis', 'hair styling', 'beauty courses',
             'makeup artist', 'beauty appointment', 'nail designs', 'wig styles']
    subjects = ['makeup', 'skincare', 'hair', 'hairstyle', 'haircut', 'hair color',
                'nail', 'nail polish', 'manicure', 'pedicure', 'eyebrow',
                'eyelash', 'lipstick', 'eyeshadow', 'foundation', 'concealer',
                'blush', 'contour', 'eyeliner', 'mascara', 'lip gloss',
                'bridal makeup', 'wedding hairstyle', 'party makeup',
                'natural makeup', 'Korean makeup', 'Indian makeup',
                'African braids', 'braided hair', 'curly hair', 'short hair',
                'long hair', 'mens hair', 'beard', 'mustache', 'wig',
                'hair extensions', 'henna', 'mehndi', 'acne', 'sensitive skin',
                'dry skin', 'oily skin', 'anti aging', 'sunscreen',
                'facial massage', 'face yoga', 'skin tone', 'cosmetic',
                'beauty', 'salon', 'barber', 'spa', 'perfume', 'fragrance',
                'essential oil', 'hair removal', 'waxing', 'lash',
                'tattoo makeup', 'permanent makeup', 'microblading']
    templates = ['{} tutorials', '{} ideas', '{} tips', '{} guide', '{} styles',
                 '{} routine', '{} tracker', '{} products', '{} course',
                 '{} virtual try on', '{} appointment', '{} professional']
    places = ['New York', 'Los Angeles', 'Chicago', 'Houston', 'Miami', 'Dallas',
              'Atlanta', 'Boston', 'Seattle', 'San Francisco', 'London',
              'Toronto', 'Sydney', 'Paris', 'Berlin', 'Dubai', 'Delhi',
              'Mumbai', 'Karachi', 'Lahore', 'Dhaka', 'Jakarta', 'Manila',
              'Bangkok', 'Kuala Lumpur', 'Singapore', 'Seoul', 'Tokyo',
              'Sao Paulo', 'Mexico City', 'Lagos', 'Nairobi', 'Johannesburg',
              'Cairo', 'Istanbul', 'Riyadh']
    services = ['beauty salon', 'hair salon', 'barber', 'nail salon',
                'makeup artist', 'beauty booking', 'spa', 'beauty supply']
    variants = [template.format(subject) for subject in subjects for template in templates]
    variants += [f'{service} {place}' for place in places for service in services]
    random.Random(5168).shuffle(variants)
    # All searches use the same U.S. storefront, including foreign-language terms.
    broad += ['belleza', 'maquillaje', 'peinados', 'uñas', 'beleza', 'maquiagem',
              'cabelo', 'beauté', 'maquillage', 'coiffure', 'kosmetik',
              'schminken', 'bellezza', 'trucco', 'kecantikan', 'make up wajah']
    return list(dict.fromkeys(broad + variants))


def auto_queries():
    broad = ['auto and vehicles', 'car maintenance', 'used cars', 'car scanner',
             'OBD2', 'car diagnostics', 'vehicle tracking', 'car buying', 'car parts',
             'fuel log', 'mileage tracker', 'electric vehicle charging', 'EV charging',
             'motorcycle maintenance', 'car rental', 'parking', 'dash cam',
             'driving test', 'VIN decoder', 'car insurance', 'car remote control',
             'tire pressure', 'auto repair', 'car dealership', 'truck diagnostics',
             'vehicle inspection', 'car wash', 'motorcycle', 'fleet management',
             'roadside assistance', 'vehicle history', 'car auction', 'car tuning',
             'car service', 'motorcycle parts', 'auto loan calculator', 'speedometer',
             'car dashboard', 'car audio', 'vehicle registration', 'car alarm',
             'car owner manual', 'automotive news', 'license plate lookup',
             'car sale', 'diesel engine', 'car sharing', 'RV maintenance']
    makes = ['Toyota', 'Honda', 'Ford', 'Chevrolet', 'Tesla', 'BMW', 'Mercedes Benz',
             'Audi', 'Volkswagen', 'Hyundai', 'Kia', 'Nissan', 'Mazda', 'Subaru',
             'Volvo', 'Lexus', 'Jeep', 'Dodge', 'Ram', 'GMC', 'Buick', 'Cadillac',
             'Chrysler', 'Lincoln', 'Acura', 'Infiniti', 'Mitsubishi', 'Suzuki',
             'Fiat', 'Peugeot', 'Renault', 'Citroen', 'Skoda', 'Seat', 'Opel',
             'Porsche', 'Land Rover', 'Jaguar', 'Mini', 'Polestar', 'Rivian',
             'Lucid', 'BYD', 'MG', 'Geely', 'Chery', 'Tata', 'Mahindra', 'Isuzu',
             'Daihatsu', 'Dacia', 'Alfa Romeo', 'Saab', 'Smart', 'Great Wall',
             'Yamaha', 'Kawasaki', 'Ducati', 'KTM', 'Harley Davidson', 'Royal Enfield']
    tasks = ['diagnostics', 'OBD', 'maintenance', 'repair', 'parts', 'manual',
             'remote', 'service', 'used cars', 'dealership', 'charging', 'owners']
    places = ['USA', 'Canada', 'UK', 'Australia', 'India', 'Pakistan', 'Germany',
              'France', 'Italy', 'Spain', 'Mexico', 'Brazil', 'Japan', 'Korea',
              'Indonesia', 'Malaysia', 'Thailand', 'Vietnam', 'Philippines',
              'UAE', 'Saudi Arabia', 'Turkey', 'Egypt', 'South Africa', 'Nigeria',
              'Kenya', 'Poland', 'Ukraine', 'Netherlands', 'Sweden', 'Norway']
    services = ['used cars', 'car rental', 'car parts', 'EV charging', 'parking',
                'driving test', 'car insurance', 'car wash', 'motorcycle sale',
                'vehicle inspection', 'car auction', 'auto repair']
    variants = [f'{make} {task}' for make in makes for task in tasks]
    variants += [f'{service} {place}' for place in places for service in services]
    random.Random(5168).shuffle(variants)
    # Discovery still requests U.S. listings, regardless of query wording.
    return list(dict.fromkeys(broad + variants))


def art_queries():
    broad = ['art and design', 'drawing', 'painting', 'sketchbook', 'coloring', 'logo maker',
             'graphic design', 'digital art', 'animation', 'calligraphy', 'pixel art',
             'AI art generator', 'AI video generator', 'learn to draw', 'poster maker',
             'mandala coloring', 'tattoo design', 'interior design', 'fashion design',
             '3D modeling', 'stencil art', 'origami', 'crochet patterns', 'wallpaper maker',
             'photo art', 'name art', 'graffiti', 'embroidery design', 'anime drawing',
             'AR drawing', 'sketch tracing', 'nail art', 'mehndi design', 'paint by number']
    subjects = ['animals', 'anime', 'manga', 'cartoon', 'comics', 'flowers', 'faces', 'portraits',
                'landscapes', 'nature', 'cars', 'motorcycles', 'dragons', 'dinosaurs', 'birds',
                'cats', 'dogs', 'horses', 'unicorn', 'mermaid', 'princess', 'fashion', 'dress',
                'shoes', 'jewelry', 'tattoo', 'mandala', 'geometric', 'abstract', 'graffiti',
                'kawaii', 'chibi', 'pixel', 'doodle', 'zentangle', 'calligraphy', 'lettering',
                'alphabet', 'numbers', 'architecture', 'house', 'room', 'furniture', 'garden',
                'kitchen', 'embroidery', 'cross stitch', 'crochet', 'knitting', 'origami',
                'paper craft', 'clay', 'pottery', 'watercolor', 'oil painting', 'acrylic',
                'pencil', 'charcoal', 'pastel', 'marker', 'ink', 'brush', 'sand', 'ribbon',
                'hair', 'nails', 'henna', 'mehndi', 'rangoli', 'kolam', 'diwali', 'christmas',
                'halloween', 'easter', 'birthday', 'wedding', 'valentine', 'ramadan', 'eid',
                'logo', 'business card', 'poster', 'flyer', 'invitation', 'greeting card',
                'banner', 'thumbnail', 'sticker', 'emoji', 'avatar', 'wallpaper', 't shirt',
                'mosaic', 'bead', 'quilt', 'stained glass', 'pattern', 'silhouette', 'outline',
                'tracing', 'flipbook', 'stop motion', 'vector', 'svg', 'typography', 'font',
                'collage', 'scrapbook', 'color palette', 'color wheel', 'color mixing',
                'wood carving', 'sculpture', '3d model', 'AI image', 'AI video']
    templates = ['{} drawing', '{} design', '{} art', '{} maker', '{} coloring',
                 'learn {}', '{} ideas', '{} editor', '{} patterns']
    variants = [template.format(subject) for template in templates for subject in subjects]
    random.Random(5168).shuffle(variants)
    # Non-English query words can find apps offered in the same U.S. storefront.
    broad += ['dibujo', 'pintura', 'diseño', 'colorear', 'desenho', 'pintar', 'dessin',
              'coloriage', 'zeichnen', 'malen', 'رسم', 'تصميم', 'تلوين', 'ドローイング',
              'お絵かき', '그림', '绘画', 'menggambar', 'mewarnai', 'ड्राइंग']
    return list(dict.fromkeys(broad + variants))
