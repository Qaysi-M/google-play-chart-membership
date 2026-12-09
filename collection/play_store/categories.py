"""Category names and recorded search seeds for the non-game study."""
import random


# Order follows the agreed non-game category list. Google uses singular IDs
# for Communication and Video Players, even when the display names differ.
CATEGORY_NAMES = {
    'ART_AND_DESIGN': ('Art & Design', 'Art and Design'),
    'AUTO_AND_VEHICLES': ('Auto & Vehicles', 'Auto and Vehicles'),
    'BEAUTY': ('Beauty',),
    'BOOKS_AND_REFERENCE': ('Books & Reference', 'Books and Reference'),
    'BUSINESS': ('Business',), 'COMICS': ('Comics',),
    'COMMUNICATION': ('Communication', 'Communications'), 'DATING': ('Dating',),
    'EDUCATION': ('Education',), 'ENTERTAINMENT': ('Entertainment',),
    'EVENTS': ('Events',), 'FINANCE': ('Finance',),
    'FOOD_AND_DRINK': ('Food & Drink', 'Food and Drink'),
    'HEALTH_AND_FITNESS': ('Health & Fitness', 'Health and Fitness'),
    'HOUSE_AND_HOME': ('House & Home', 'House and Home'),
    'LIBRARIES_AND_DEMO': ('Libraries & Demo', 'Libraries and Demo'),
    'LIFESTYLE': ('Lifestyle',),
    'MAPS_AND_NAVIGATION': ('Maps & Navigation', 'Maps and Navigation'),
    'MEDICAL': ('Medical',), 'MUSIC_AND_AUDIO': ('Music & Audio', 'Music and Audio'),
    'NEWS_AND_MAGAZINES': ('News & Magazines', 'News and Magazines'),
    'PARENTING': ('Parenting',), 'PERSONALIZATION': ('Personalization',),
    'PHOTOGRAPHY': ('Photography',), 'PRODUCTIVITY': ('Productivity',),
    'SHOPPING': ('Shopping',), 'SOCIAL': ('Social',), 'SPORTS': ('Sports',),
    'TOOLS': ('Tools',), 'TRAVEL_AND_LOCAL': ('Travel & Local', 'Travel and Local'),
    'VIDEO_PLAYERS': ('Video Players & Editors', 'Video Players and Editors'),
    'WEATHER': ('Weather',),
}

SEEDS = {
    'BOOKS_AND_REFERENCE': 'ebook reader|audiobooks|novels|romance books|fantasy books|science fiction books|mystery books|book library|public library|dictionary|thesaurus|translation dictionary|encyclopedia|Bible|Quran|Hadith|Torah|Bhagavad Gita|prayer book|hymn book|children books|poetry|short stories|book summaries|book tracker|EPUB reader|PDF reader|Manga reader|field guide|bird identification|plant identification|law reference|history books|cookbooks|language phrasebook',
    'BUSINESS': 'invoice maker|business card|point of sale|inventory management|employee scheduling|time clock|payroll|job search|resume builder|CRM|sales management|project management|document scanner|PDF editor|electronic signature|business phone|video meeting|remote desktop|delivery management|fleet management|construction management|work order|expense report|accounting|customer support|visitor management|warehouse management|real estate agent|staff attendance|business analytics',
    'COMICS': 'comics|comic reader|manga|manhwa|manhua|webtoon|webcomics|graphic novels|comic books|superhero comics|romance comics|fantasy comics|horror comics|action manga|comedy manga|comic library|comic collection|comic strip|CBZ reader|CBR reader|digital comics|indie comics|comic catalog|manga tracker',
    'COMMUNICATION': 'messenger|SMS|text messaging|email|email client|web browser|private browser|video call|voice call|walkie talkie|VoIP|phone dialer|caller ID|call blocker|contacts backup|group chat|team chat|business messaging|secure messaging|internet phone|fax|virtual phone number|second phone number|spam call blocker|parent school communication|community messaging|translation chat|Bluetooth chat|WiFi calling|voice mail',
    'DATING': 'dating|dating app|matchmaking|singles|serious dating|marriage|matrimony|Muslim dating|Christian dating|Jewish dating|Hindu matrimony|senior dating|over 50 dating|LGBT dating|gay dating|lesbian dating|bisexual dating|divorced dating|single parents dating|international dating|local dating|video dating|speed dating|blind dating|long distance dating|Asian dating|Black dating|Latino dating|Indian dating|European dating',
    'EDUCATION': 'learn English|learn Spanish|learn French|learn Arabic|learn Chinese|learn Japanese|math learning|algebra|calculus|statistics|physics|chemistry|biology|history learning|geography quiz|coding courses|learn Python|learn programming|flashcards|exam preparation|SAT preparation|IELTS|TOEFL|driving theory|language learning|school learning|preschool learning|alphabet learning|reading practice|homeschool|teacher classroom|student planner|online courses|music lessons|sign language',
    'ENTERTAINMENT': 'streaming movies|watch TV|TV shows|live television|short drama|anime streaming|movie guide|cinema|comedy|jokes|prank sounds|soundboard|memes|magic tricks|karaoke|celebrity news|fan community|radio entertainment|funny videos|virtual pet|fortune teller|horoscope entertainment|VR videos|IPTV player|movie tracker|cartoon videos|podcast entertainment|party entertainment',
    'EVENTS': 'events|event tickets|concert tickets|festival|conference|meetup events|local events|wedding planning|event organizer|event check in|ticket scanner|sports tickets|movie tickets|exhibition|trade show|convention|community events|nightlife events|party invitations|event calendar|church events|school events|university events|charity events|marathon events|music festival|cultural events|networking events',
    'FINANCE': 'mobile banking|credit union|budget planner|expense tracker|personal finance|money transfer|digital wallet|payment|investment|stock trading|portfolio tracker|cryptocurrency|insurance|tax calculator|income tax|loan calculator|mortgage calculator|credit score|savings tracker|retirement planner|currency converter|bill reminder|debt payoff|financial news|forex|bookkeeping|business banking|prepaid card|remittance|pension',
    'FOOD_AND_DRINK': 'food delivery|restaurant ordering|recipes|meal planner|grocery list|restaurant booking|coffee rewards|pizza delivery|burger ordering|bakery|cooking recipes|vegetarian recipes|vegan recipes|keto recipes|healthy recipes|dessert recipes|cocktail recipes|wine guide|beer guide|restaurant reviews|food truck|meal prep|recipe organizer|food scanner|nutrition recipes|Indian recipes|Chinese recipes|Italian recipes|Mexican recipes|Japanese recipes',
    'HEALTH_AND_FITNESS': 'fitness workout|home workout|gym workout|running tracker|walking tracker|step counter|cycling fitness|yoga|pilates|meditation|sleep tracker|calorie counter|weight loss|diet planner|water reminder|habit tracker|strength training|personal trainer|stretching|breathing exercises|heart rate|blood pressure tracker|period tracker|fasting tracker|mental wellbeing|workout log|HIIT|swimming workout|dance fitness|senior fitness',
    'HOUSE_AND_HOME': 'real estate|homes for sale|apartment rental|house rental|property search|home design|interior design|floor plan|room planner|smart home|home security|home camera|home automation|cleaning schedule|home maintenance|garden planning|home improvement|home inventory|rent payment|tenant portal|property management|mortgage|home renovation|furniture planner|housekeeping|plumber|electrician|moving checklist|home inspection|resident community',
    'LIBRARIES_AND_DEMO': 'Android library demo|UI demo|widget demo|material design demo|animation demo|camera demo|Bluetooth demo|USB demo|NFC demo|sensor demo|OpenGL demo|Vulkan demo|WebView demo|React Native demo|Flutter demo|Unity demo|AR demo|VR demo|text to speech engine|speech recognition demo|font library|icon library|app component demo|developer sample|API demo|SDK demo|barcode demo|printer SDK|payment SDK|device test demo',
    'LIFESTYLE': 'daily planner|habit journal|personal journal|diary|horoscope|astrology|numerology|tarot|prayer times|church community|spirituality|wedding planner|fashion style|outfit planner|closet organizer|loyalty rewards|pet care|dog training|cat care|hobby tracker|craft ideas|home inspiration|life goals|affirmations|motivation|gratitude journal|relationship advice|community club|volunteering|donation',
    'MAPS_AND_NAVIGATION': 'GPS navigation|offline maps|transit maps|bus tracker|train tracker|subway map|metro map|traffic alerts|truck navigation|marine navigation|hiking maps|walking navigation|cycling maps|motorcycle navigation|route planner|delivery route|speed camera|parking finder|GPS coordinates|compass|public transportation|ferry schedule|taxi driver|rideshare driver|fleet tracking|GPS speedometer|road maps|topographic maps|nautical charts|aviation navigation',
    'MEDICAL': 'medical reference|drug reference|pill identifier|medication reminder|medical calculator|clinical guidelines|anatomy|nursing reference|pharmacy|patient portal|telemedicine|doctor appointment|dental care|diabetes management|blood glucose|blood pressure|pregnancy medical|radiology|ECG|medical dictionary|ICD codes|first aid|emergency medicine|pediatrics|cardiology|dermatology|ophthalmology|veterinary medicine|laboratory results|medical records',
    'MUSIC_AND_AUDIO': 'music player|audio player|radio|internet radio|FM radio|podcast player|audiobook player|equalizer|bass booster|music streaming|DJ mixer|beat maker|music production|audio recorder|voice recorder|audio editor|MP3 cutter|ringtone maker|guitar tuner|metronome|piano keyboard|drum machine|music notation|sheet music|lyrics|karaoke singing|classical music|jazz radio|country radio|hip hop music|religious music|sleep sounds',
    'NEWS_AND_MAGAZINES': 'news|local news|world news|breaking news|newspaper|magazine|RSS reader|news aggregator|business news|technology news|science news|sports news|political news|financial news|health news|entertainment news|automotive news|fashion magazine|travel magazine|history magazine|community newspaper|weather news|radio news|TV news|international news|African news|Asian news|European news|Latin America news|student newspaper',
    'PARENTING': 'parenting|baby tracker|breastfeeding tracker|baby sleep|baby feeding|diaper tracker|baby milestones|pregnancy tracker|pregnancy calendar|contraction timer|baby names|baby development|child development|parenting advice|childcare|daycare|family organizer|co parenting|parental control|baby monitor|white noise baby|lullabies|potty training|toddler activities|kids chores|family calendar|baby led weaning|school parent|parent community|child safety',
    'PERSONALIZATION': 'wallpaper|live wallpaper|4K wallpaper|HD wallpaper|AMOLED wallpaper|anime wallpaper|nature wallpaper|car wallpaper|abstract wallpaper|launcher|home screen|lock screen|icon pack|theme|widgets|clock widget|weather widget|keyboard theme|fonts|ringtones|notification sounds|always on display|edge lighting|charging animation|volume panel|navigation bar|status bar|wallpaper changer|photo widget|calendar widget',
    'PHOTOGRAPHY': 'camera|photo editor|photo collage|photo filters|selfie camera|beauty camera|portrait camera|professional camera|manual camera|RAW camera|photo gallery|photo organizer|photo backup|photo restoration|AI photo editor|background remover|photo retouch|photo frames|photo slideshow|passport photo|photo resize|image converter|photo compression|watermark|long exposure|time lapse camera|panorama camera|film camera|photo printing|photo sharing',
    'PRODUCTIVITY': 'notes|notepad|to do list|task manager|calendar|planner|reminders|alarm reminder|document editor|spreadsheet|presentation|PDF reader|PDF scanner|file manager|cloud storage|backup|password manager|keyboard|clipboard|calculator|unit converter|pomodoro|focus timer|time tracking|mind map|whiteboard|project planner|shopping list|voice typing|digital notebook|bookmark manager|document signing',
    'SHOPPING': 'online shopping|marketplace|coupons|cashback|price comparison|grocery shopping|fashion shopping|shoe shopping|electronics shopping|beauty shopping|home shopping|furniture shopping|baby shopping|pet supplies|sports shopping|book shopping|second hand shopping|thrift shopping|auctions|wholesale|local shopping|shopping rewards|loyalty card|barcode shopping|gift shopping|shopping deals|luxury shopping|handmade shopping|auto parts shopping|pharmacy shopping',
    'SOCIAL': 'social network|community|friends|group chat social|photo sharing social|video sharing social|live streaming social|voice chat social|local community|neighborhood|professional network|fan community|hobby community|gaming community|parent community|student community|travel community|language exchange|pen pals|anonymous community|private social network|family social|faith community|volunteer community|pet community|book community|music community|sports community|alumni network|club community',
    'SPORTS': 'sports scores|football scores|soccer scores|basketball scores|baseball scores|hockey scores|cricket scores|rugby scores|tennis scores|golf scores|volleyball scores|handball scores|badminton|table tennis|motorsport|Formula 1|NASCAR|cycling sports|running race|swimming sports|skiing|snowboarding|fishing|hunting|fantasy football|fantasy baseball|team management|sports coaching|tournament manager|sports club|sports tickets|live sports',
    'TOOLS': 'calculator|unit converter|flashlight|QR scanner|barcode scanner|file manager|battery monitor|device info|system monitor|network analyzer|WiFi analyzer|Bluetooth tools|VPN|DNS changer|speed test|screen recorder|remote control|TV remote|smart device|compass|level tool|ruler|magnifier|sound meter|metal detector|sensor tools|screen mirror|phone cleaner|app manager|automation|timer|stopwatch',
    'TRAVEL_AND_LOCAL': 'travel booking|flights|hotels|vacation rentals|hostels|car rental|taxi|ride sharing|bus tickets|train tickets|ferry tickets|cruise booking|travel itinerary|trip planner|city guide|tour guide|travel translator|camping|RV travel|national parks|hiking trails|travel expenses|currency travel|passport travel|airport guide|flight tracker|travel deals|tour booking|local attractions|public transport tickets|travel community',
    'VIDEO_PLAYERS': 'video player|media player|MP4 player|MKV player|AVI player|HD video player|4K video player|VLC player|video editor|video cutter|video trimmer|video merger|video compressor|video converter|subtitle player|subtitle editor|video subtitles|slow motion video|time lapse video|screen recording|video collage|music video maker|slideshow video|video filters|video effects|video streaming player|IPTV|cast video|DLNA player|VR video player|video downloader',
    'WEATHER': 'weather forecast|weather radar|local weather|hourly weather|daily weather|weather widget|live weather|severe weather alerts|storm tracker|hurricane tracker|tornado alerts|lightning tracker|rain radar|rain alerts|snow forecast|ski weather|wind forecast|marine weather|aviation weather|fishing weather|tide forecast|UV index|air quality|pollen forecast|barometer|thermometer|weather station|weather satellite|moon phase|sunrise sunset|weather maps|agricultural weather',
}

REGIONS = ['USA', 'Canada', 'UK', 'Australia', 'India', 'Germany', 'France',
           'Spain', 'Italy', 'Mexico', 'Brazil', 'Japan', 'Korea', 'Indonesia',
           'Malaysia', 'Philippines', 'Thailand', 'Vietnam', 'Pakistan',
           'Bangladesh', 'UAE', 'Saudi Arabia', 'Turkey', 'Egypt', 'Nigeria',
           'Kenya', 'South Africa', 'Poland', 'Netherlands', 'Sweden',
           'New York', 'California', 'Texas', 'Florida', 'London', 'Toronto']


def category_queries(category):
    seeds = SEEDS[category].split('|')
    variants = [f'{term} {region}' for term in seeds for region in REGIONS]
    variants += [f'{modifier} {term}' for term in seeds
                 for modifier in ['offline', 'free', 'English', 'Spanish', 'Arabic',
                                  'French', 'Hindi', 'Portuguese', 'German', 'Chinese']]
    random.Random(5168).shuffle(variants)
    return list(dict.fromkeys([CATEGORY_NAMES[category][0]] + seeds + variants))


REMAINING_CATEGORIES = [category for category in CATEGORY_NAMES
                        if category not in ('ART_AND_DESIGN', 'AUTO_AND_VEHICLES', 'BEAUTY')]
