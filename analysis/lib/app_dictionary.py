"""Field definitions for the metadata and review-feature dictionaries."""

def spec(description,kind,values,notes='',missing='Blank: unavailable or not applicable in the saved source; preserved without imputation.'):
    return dict(description=description,data_type=kind,values_or_format=values,missing_meaning=missing,notes=notes)


def metadata_definitions():
    boolean = 'True / False, as exported by the collector'
    iso = 'ISO 8601 timestamp with timezone offset'
    result = {
        'app_id':spec('Unique app identifier and join key shared with apps_review_features.csv.','text','Google Play package/application ID','Join by app_id, never by row position. Identical to the preserved appId column.','Required; no missing IDs.'),
        'category':spec('Category assigned to the app in this collection.','categorical text','Google Play category code; 32 categories in this dataset','Collection grouping; genreId is the original listing field.'),
        'collected_review_count':spec('Number of review records saved for this app before the 5,000-review release cap.','integer','Nonnegative record count','Equals retained_review_count + archived_review_count. This is a collection count, not the store-reported reviews field.'),
        'retained_review_count':spec('Number of collected reviews retained in the capped raw release.','integer','0 through 5000','Newest collected review timestamps were retained, with missing dates last and review-ID tie breaking. The feature analysis uses a random sample of up to 200 of these reviews.'),
        'archived_review_count':spec('Number of collected reviews moved to the excess-review archive.','integer','Nonnegative record count','Reviews were archived, not discarded; see the original capped release archive.'),
        'source_run':spec('Original collection run that supplied the app record.','text','Run-directory name','Provenance key for the original per-category collection files.'),
        'adSupported':spec('Advertising-support flag returned with the store listing.','boolean text',boolean,'Preserved scraper flag; does not describe users\' opinions about ads. Related to containsAds; both original fields are retained.'),
        'appId':spec('Original Google Play application identifier field.','text','Google Play package/application ID','Duplicate identifier retained from the original metadata. Use app_id to join the two delivered tables.'),
        'categories':spec('Category objects returned with the store listing.','JSON array in a CSV cell','Array of objects with name and id, or []','Parse the cell as JSON. [] is an empty returned list, not a blank cell or proof that the app has no category.'),
        'chart_collected_at':spec('Time the relevant category chart snapshot was collected.','timestamp text',iso,'This is the chart-snapshot time, not the app metadata collection time.'),
        'charted_top_200':spec('Binary analysis outcome: whether the app was observed in its collected category Top Free chart snapshot.','boolean text','True / False','True: observed in the saved chart. False: not observed, including 2,003 originally blank labels recoded to False by agreement of Mohammed Qaysi and Yoav Noiman. The 200 in the column name is the collection target, not a requirement for a False label. This is recorded chart membership, not a claim about an unobserved rank. Original labels remain in data/processed/play_store_capped_5000/v1/apps.csv.','No missing values in this analysis bundle; original blank labels were recoded to False.'),
        'collected_at':spec('Time the app metadata record was collected.','timestamp text',iso,'Collection timestamp, separate from release and update dates.'),
        'comments':spec('Listing-level comment snippets returned by the metadata scraper.','JSON array in a CSV cell','Array of comment strings; every value is [] in this release','This field is retained as original metadata. It does not contain the separately collected full review corpus or the review-feature analyses.'),
        'containsAds':spec('Contains-ads flag returned with the listing.','boolean text',boolean,'Related to adSupported. The scraper has a False fallback; this flag is not an independent audit of advertising.'),
        'contentRating':spec('Store content/age rating label for the app.','text','Source labels such as Everyone or Teen','This is a content rating, not the numeric user-rating score.'),
        'contentRatingDescription':spec('Additional descriptors accompanying the content rating.','text','Source-provided descriptor text'),
        'currency':spec('Currency code associated with the listed app price.','text','Currency code, for example USD','Use with price and originalPrice. In-app product price strings may contain their own currency formatting.'),
        'description':spec('Full app-listing description returned as plain text.','text','Unicode text; may contain line breaks','Quoted multiline CSV field. Read with a CSV parser rather than counting physical lines.'),
        'descriptionHTML':spec('Full app-listing description with HTML markup.','HTML text','HTML string','Preserved listing content, not a generated description.'),
        'developer':spec('Developer or publisher display name on the listing.','text','Source-provided display name'),
        'developerAddress':spec('Developer contact/postal address returned by the store.','text','Source-provided address; may contain line breaks'),
        'developerEmail':spec('Developer contact email returned by the store.','text','Email-address string','A listing contact field; not independently verified.'),
        'developerId':spec('Developer identifier parsed from the store developer link.','text','Identifier string; may look numeric','Keep as text to preserve the original identifier.'),
        'developerWebsite':spec('Developer website link returned by the store.','URL text','Source URL'),
        'discovery':spec('Recorded route used to discover the app during collection.','text','chart or search:<query>','Search-discovered apps are a discovery sample, not a random sample of all Google Play apps.'),
        'free':spec('Whether the listed upfront app price was free at collection time.','boolean text',boolean,'Free does not mean the app lacks subscriptions, in-app purchases, or ads. The collection accepted free apps.'),
        'genre':spec('Human-readable primary category name from the listing.','text','Source category label, for example Art & Design'),
        'genreId':spec('Primary category identifier from the listing.','categorical text','Google Play category code','Original listing field; compare with the collection grouping category.'),
        'headerImage':spec('Listing header/banner image link.','URL text','Image URL'),
        'histogram':spec('Store-reported counts in the five user-star-rating buckets.','JSON array in a CSV cell','[one_star_count, two_star_count, three_star_count, four_star_count, five_star_count]','Not the histogram of the sampled reviews. The scraper has an all-zero fallback; source counts and defaults are preserved.'),
        'icon':spec('App icon image link.','URL text','Image URL'),
        'inAppProductPrice':spec('Displayed price or price range for in-app products.','text','Formatted source string, for example $4.99 - $45.99 per item','Not a single numeric price; preserve the currency/range/unit text.'),
        'installs':spec('Formatted install-count band displayed by the store.','text','Source string, for example 1,000,000+','Includes punctuation and a possible plus sign; minInstalls is the numeric lower bound.'),
        'lastUpdatedOn':spec('Human-readable app update date from the listing.','date text','Source-formatted date, for example Oct 9, 2026','Companion display field to updated; no date imputation or normalization was applied.'),
        'minInstalls':spec('Numeric lower bound of the displayed install-count band.','integer','Nonnegative install count','Not a count of active users or reviewers.'),
        'observed_chart_rank':spec('One-based position of an app actually observed in the chart snapshot.','nullable integer','1 through the number of observed chart entries, at most 200','An unobserved app has no assigned rank; blank is not rank 201.','Blank: app not observed in the captured chart, or no usable snapshot.'),
        'offersIAP':spec('Whether the store listing indicates in-app purchases.','boolean text',boolean,'The scraper has a False fallback; a free upfront price can coexist with offersIAP=True.'),
        'originalPrice':spec('Original pre-discount app price returned by the scraper.','numeric','Currency units from currency','Blank for every app in this release; preserved as returned. No original price was inferred.'),
        'permissions':spec('Permission groups and permission descriptions returned for the app.','JSON object or null in a CSV cell','Object mapping group names to arrays of permission descriptions; {} or null may occur','Parse as JSON. Empty/missing permission output is not proof the app requests no permissions.','Blank or JSON null: unavailable. {}: empty returned object; retained without interpretation.'),
        'price':spec('Listed upfront app purchase price.','numeric','Currency units from currency; zero means the returned upfront price is zero','Not an in-app purchase or subscription price. The scraper converts price micro-units to currency units.'),
        'privacyPolicy':spec('Privacy-policy link returned by the listing.','URL text','Source URL','Presence of a URL does not establish the content or quality of the policy.'),
        'ratings':spec('Number of user ratings reported by the store.','integer','Nonnegative count as supplied','Includes star ratings and is separate from the store-reported text-review count and the number collected.'),
        'realInstalls':spec('Numeric install-count field exposed by the scraper under the name realInstalls.','integer','Nonnegative count as supplied','Preserved source field; not independently verified as an exact install or active-user count.'),
        'released':spec('App release date text returned by the listing.','date text','Source-formatted date string','Keep the original string until any later date cleaning.'),
        'reviews':spec('Store-reported number of written reviews for the app.','integer','Nonnegative count as supplied','A metadata count, not review text and not the number scraped, retained, or analyzed. Use the explicitly named collection counts for those totals.'),
        'sale':spec('Sale/discount flag returned by the scraper.','boolean text',boolean,'False for every app in this release. The scraper has a False fallback; values are preserved as returned.'),
        'saleText':spec('Sale-related display text returned by the scraper.','text','Source-provided sale text','Blank for every app in this release.'),
        'saleTime':spec('Sale-related time value returned by the scraper.','raw source value','No nonblank values observed','Blank for every app in this release; the time unit/interpretation was not established by these data.'),
        'score':spec('Aggregate user star-rating score reported by the store.','numeric','Source star-score scale, usually 1 to 5; any returned zero is preserved','Distinct from overall_sentiment, which is inferred from review text. No cleaning of unrated/default values was performed.'),
        'screenshots':spec('App-listing screenshot links.','JSON array in a CSV cell','Array of image URLs, or []','Parse as JSON; an empty list is distinct from a blank cell.'),
        'summary':spec('Short app-listing summary.','text','Source-provided Unicode text'),
        'title':spec('App title displayed in the store listing.','text','Source-provided app name','Titles need not be unique; use app_id for identification.'),
        'updated':spec('App update timestamp returned by the Python scraper.','nullable integer','Unix timestamp in seconds since 1970-01-01 UTC','Seconds, not milliseconds. Companion source display date: lastUpdatedOn.'),
        'url':spec('Google Play listing URL used/returned for the app.','URL text','Google Play details URL','Collection used the US storefront and English-language listing requests.'),
        'version':spec('App version string returned by the listing.','text','Version text or Varies with device','Keep as text. Varies with device may be the scraper fallback.'),
        'video':spec('App promotional video link returned by the listing.','URL text','Source video URL'),
        'videoImage':spec('Thumbnail/preview image link associated with the promotional video.','URL text','Source image URL'),
    }
    return result


def review_definitions():
    features = {
        'core_task_quality':('Opinion about the usefulness, outcomes, or quality of the app\'s main function.','Examples include learning, drawing, and savings. Generic praise alone does not establish task quality.'),
        'usability':('Opinion about ease of use, navigation, clarity, manual effort, and workflow.','Ease of use is separate from visual appearance and technical speed.'),
        'reliability':('Opinion about crashes, freezes, malfunction, saving/recovery, and loss of work or state.','Positive means favorable reliability; negative means reported failures. A desired but absent feature is not automatically a malfunction.'),
        'performance':('Opinion about technical loading speed, responsiveness, lag, or resource consumption.','Includes battery/storage concerns; manual task effort alone is usability. Generic works smoothly does not automatically establish speed or UI animation.'),
        'pricing_paywalls':('Opinion about prices, subscriptions, affordability, value for money, and paid access restrictions.','Separate from unexpected charges, redemption trouble, or explicit distrust.'),
        'advertising':('Opinion about ad frequency, interruptions, ad closing, and rewarded ads.','An explicitly neutral ad-related request can contribute zero rather than negative sentiment.'),
        'notifications_engagement':('Opinion about notifications, reminders, motivation, streaks, gamification, pressure, or nonmonetary usage limits.','Do not automatically treat usage limits as pricing without an explicit monetary connection.'),
        'account_access':('Opinion about sign-up, login, forced logouts, account recovery, linked accounts, and restrictions.','These labels do not independently establish security breaches.'),
        'support':('Opinion about a reported customer-support interaction, responsiveness, helpfulness, or resolution.','Please fix alone does not establish an actual support interaction.'),
        'billing_trust':('Opinion about unexpected charges/fees, monetary transparency, redemption/withdrawal, or explicit distrust.','A scam accusation expresses distrust; it is not verification of fraud. Ordinary savings alone concern task quality.'),
        'content_relevance':('Opinion about the selection, relevance, breadth, or availability of offers, lessons, content, or tools.','Paid access to an existing item is not automatically missing content.'),
        'ui_design':('Opinion about the visual appearance of the app interface.','Includes colors, typography, icons, layout aesthetics, beauty and clutter. Excludes ease alone, game graphics, generated artwork, and drawing tools.'),
        'interface_motion':('Opinion about fluidity of scrolling, screen transitions, gesture animation, or animated interface feedback.','This is the app interface feeling fluid or stuttering. It excludes tools for creating animations, video playback, and generic speed.'),
        'overall_sentiment':('Overall opinion expressed in the review text, independently of its star rating.','Material current praise and criticism can be mixed. Past praise followed only by present criticism is evaluated as the current negative opinion. Off-topic or uninterpretable text is excluded.'),
    }
    sampling = ('App-level mean based on up to 200 uniformly randomly selected retained reviews per app; all are used when fewer. '
                'R seed 51682026; 2,846,364 selected reviews overall. Model: gpt-6-luna. '
                'Exact duplicate text reuses the label but each original selected review contributes separately. '
                'Stars/chart membership were not model inputs. These are model-inferred reviewer opinions, not independently verified app properties. '
                'Support counts and per-review labels remain in data/processed/play_store_review_features/v1/.')
    result = {'app_id':spec('Unique app identifier matching apps_metadata.csv.','text','Google Play package/application ID','Join the tables by app_id, never by row position. All 28,856 apps are included.','Required; no missing IDs.')}
    for name,(description,boundary) in features.items():
        result[name] = spec(description,'nullable numeric','App score in [-1, 1]. -1: all assessed opinions negative; +1: all positive. 0 can mean neutral/mixed opinions or balancing positive and negative opinions.',
            'Formula: (P - M) / (P + M + Z), where P, M, Z count positive (+1), negative (-1), and mixed/neutral (0) review labels. '
            'Unmentioned (X) and unclear (U) labels are excluded, not counted as zero. '+boundary+' '+sampling,
            'Blank: no assessable opinion for this field in the selected reviews, including apps with no reviews. Never replace this with neutral zero.')
    return result
