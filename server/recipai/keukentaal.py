"""Keukenwoordenlijst voor de vertaler: vaste vertalingen voor ingrediënten en keukentermen,
en correcties op typische fouten van een algemeen vertaalmodel.

Drie hulpjes voor vertaler.py:
  vaste_vertaling(tekst)   korte stukjes (ingrediëntnamen, tussenkopjes) direct uit de woordenlijst
  voorbewerk(zin)          maten beschermen en vaste termen alvast vervangen, vóór het vertaalmodel
  nabewerk(vertaling)      maten terugzetten, bekende fouten herstellen, hoofdletter
"""

import os
import re

# ----------------------------------------------------------------------------- Engels -> Nederlands

EN_NL = {
    # meel, bakken
    "all-purpose flour": "bloem", "all purpose flour": "bloem", "plain flour": "bloem", "flour": "bloem",
    "bread flour": "broodmeel", "self-raising flour": "zelfrijzend bakmeel", "self-rising flour": "zelfrijzend bakmeel",
    "whole wheat flour": "volkorenmeel", "wholemeal flour": "volkorenmeel", "cake flour": "patentbloem",
    "almond flour": "amandelmeel", "almond meal": "amandelmeel", "coconut flour": "kokosmeel", "rye flour": "roggemeel",
    "spelt flour": "speltmeel", "rice flour": "rijstmeel", "chickpea flour": "kikkererwtenmeel",
    "gram flour": "kikkererwtenmeel", "buckwheat flour": "boekweitmeel", "oat flour": "havermeel", "tapioca flour": "tapiocameel",
    "potato flour": "aardappelzetmeel", "semolina flour": "griesmeel", "pastry flour": "patentbloem", "00 flour": "bloem type 00", "cornstarch": "maizena", "corn starch": "maizena", "cornflour": "maizena",
    "baking soda": "zuiveringszout", "bicarbonate of soda": "zuiveringszout", "baking powder": "bakpoeder",
    "active dry yeast": "gedroogde gist", "instant yeast": "instantgist", "dry yeast": "gedroogde gist", "yeast": "gist",
    "fresh yeast": "verse gist", "vanilla extract": "vanille-extract", "pure vanilla extract": "pure vanille-extract",
    "vanilla bean": "vanillestokje", "vanilla pod": "vanillestokje", "vanilla sugar": "vanillesuiker",
    "cocoa powder": "cacaopoeder", "unsweetened cocoa powder": "ongezoete cacaopoeder", "dutch-process cocoa": "cacaopoeder",
    "chocolate chips": "chocoladestukjes", "semi-sweet chocolate chips": "chocoladestukjes (puur)",
    "semisweet chocolate chips": "chocoladestukjes (puur)", "dark chocolate": "pure chocolade", "milk chocolate": "melkchocolade",
    "white chocolate": "witte chocolade", "gelatin": "gelatine", "sprinkles": "spikkels", "food coloring": "kleurstof",
    "rolled oats": "havermout", "old-fashioned oats": "havermout", "oats": "havermout", "oatmeal": "havermout",
    "breadcrumbs": "paneermeel", "bread crumbs": "paneermeel", "panko": "panko", "panko breadcrumbs": "panko",
    "puff pastry": "bladerdeeg", "shortcrust pastry": "kruimeldeeg", "pie crust": "taartbodem", "phyllo dough": "filodeeg",
    "filo pastry": "filodeeg",
    # suiker en zoet
    "sugar": "suiker", "granulated sugar": "kristalsuiker", "white sugar": "kristalsuiker", "caster sugar": "fijne kristalsuiker",
    "superfine sugar": "fijne kristalsuiker", "brown sugar": "bruine suiker", "light brown sugar": "lichtbruine suiker",
    "dark brown sugar": "donkerbruine suiker", "packed light brown sugar": "lichtbruine suiker (aangedrukt)",
    "packed brown sugar": "bruine suiker (aangedrukt)", "powdered sugar": "poedersuiker", "confectioners sugar": "poedersuiker",
    "confectioners' sugar": "poedersuiker", "confectioner's sugar": "poedersuiker", "icing sugar": "poedersuiker",
    "honey": "honing", "maple syrup": "ahornsiroop", "pure maple syrup": "pure ahornsiroop", "molasses": "melasse",
    "corn syrup": "maïssiroop", "golden syrup": "goudsiroop", "agave syrup": "agavesiroop", "agave nectar": "agavesiroop",
    # zuivel en eieren
    "butter": "boter", "unsalted butter": "ongezouten roomboter", "salted butter": "gezouten roomboter",
    "milk": "melk", "whole milk": "volle melk", "skim milk": "magere melk", "buttermilk": "karnemelk",
    "heavy cream": "slagroom", "heavy whipping cream": "slagroom", "whipping cream": "slagroom", "double cream": "dubbele room",
    "single cream": "kookroom", "light cream": "kookroom", "half-and-half": "koffieroom", "sour cream": "zure room",
    "crème fraîche": "crème fraîche", "creme fraiche": "crème fraîche", "cream cheese": "roomkaas", "yogurt": "yoghurt",
    "greek yogurt": "Griekse yoghurt", "plain yogurt": "naturel yoghurt", "evaporated milk": "koffiemelk", "half and half": "koffieroom",
    "sweetened condensed milk": "gecondenseerde melk", "condensed milk": "gecondenseerde melk", "egg": "ei", "eggs": "eieren",
    "large egg": "groot ei", "large eggs": "grote eieren", "egg yolk": "eidooier", "egg yolks": "eidooiers",
    "egg white": "eiwit", "egg whites": "eiwitten",
    # kaas
    "cheese": "kaas", "parmesan": "Parmezaanse kaas", "parmesan cheese": "Parmezaanse kaas", "grated parmesan": "geraspte Parmezaanse kaas",
    "freshly grated parmesan": "versgeraspte Parmezaanse kaas", "cheddar": "cheddar", "cheddar cheese": "cheddar",
    "sharp cheddar": "belegen cheddar", "mozzarella": "mozzarella", "fresh mozzarella": "verse mozzarella",
    "feta": "feta", "feta cheese": "feta", "goat cheese": "geitenkaas", "ricotta": "ricotta", "mascarpone": "mascarpone",
    "gruyere": "gruyère", "monterey jack": "Monterey Jack", "blue cheese": "blauwe kaas",
    # vet en olie
    "olive oil": "olijfolie", "extra virgin olive oil": "extra vierge olijfolie", "extra-virgin olive oil": "extra vierge olijfolie",
    "vegetable oil": "plantaardige olie", "canola oil": "raapzaadolie", "sunflower oil": "zonnebloemolie",
    "coconut oil": "kokosolie", "sesame oil": "sesamolie", "toasted sesame oil": "geroosterde sesamolie", "neutral oil": "neutrale olie",
    "cooking spray": "bakspray", "nonstick cooking spray": "bakspray", "shortening": "plantaardig bakvet", "lard": "reuzel",
    # kruiden en smaakmakers
    "salt": "zout", "kosher salt": "grof zout", "sea salt": "zeezout", "flaky sea salt": "zeezoutvlokken", "table salt": "tafelzout",
    "black pepper": "zwarte peper", "ground black pepper": "gemalen zwarte peper", "freshly ground black pepper": "versgemalen zwarte peper",
    "pepper": "peper", "salt and pepper": "zout en peper", "salt and pepper to taste": "zout en peper naar smaak",
    "kosher salt and freshly ground black pepper": "grof zout en versgemalen zwarte peper",
    "red pepper flakes": "chilivlokken", "crushed red pepper flakes": "chilivlokken", "chili flakes": "chilivlokken",
    "chili powder": "chilipoeder", "cayenne pepper": "cayennepeper", "cayenne": "cayennepeper", "paprika": "paprikapoeder",
    "smoked paprika": "gerookt paprikapoeder", "sweet paprika": "zoet paprikapoeder", "cumin": "komijn", "ground cumin": "gemalen komijn",
    "coriander": "koriander", "ground coriander": "gemalen koriander", "turmeric": "kurkuma", "ground turmeric": "kurkuma",
    "cinnamon": "kaneel", "ground cinnamon": "kaneel", "cinnamon stick": "kaneelstokje", "nutmeg": "nootmuskaat",
    "ground nutmeg": "nootmuskaat", "ground ginger": "gemberpoeder", "ginger": "gember", "fresh ginger": "verse gember",
    "cloves": "kruidnagels", "ground cloves": "gemalen kruidnagel", "allspice": "piment", "cardamom": "kardemom",
    "bay leaf": "laurierblad", "bay leaves": "laurierblaadjes", "garlic powder": "knoflookpoeder", "onion powder": "uienpoeder",
    "italian seasoning": "Italiaanse kruiden", "dried oregano": "gedroogde oregano", "oregano": "oregano", "dried thyme": "gedroogde tijm",
    "thyme": "tijm", "fresh thyme": "verse tijm", "rosemary": "rozemarijn", "fresh rosemary": "verse rozemarijn", "basil": "basilicum",
    "fresh basil": "verse basilicum", "basil leaves": "basilicumblaadjes", "parsley": "peterselie", "fresh parsley": "verse peterselie",
    "flat-leaf parsley": "platte peterselie", "italian parsley": "platte peterselie", "cilantro": "koriander", "fresh cilantro": "verse koriander",
    "dill": "dille", "fresh dill": "verse dille", "chives": "bieslook", "mint": "munt", "fresh mint": "verse munt", "sage": "salie",
    "tarragon": "dragon", "curry powder": "kerriepoeder", "garam masala": "garam masala", "star anise": "steranijs",
    "mustard": "mosterd", "dijon mustard": "dijonmosterd", "whole grain mustard": "grove mosterd", "ketchup": "ketchup",
    "mayonnaise": "mayonaise", "soy sauce": "sojasaus", "low-sodium soy sauce": "zoutarme sojasaus", "fish sauce": "vissaus",
    "worcestershire sauce": "worcestershiresaus", "hot sauce": "hete saus", "sriracha": "sriracha", "oyster sauce": "oestersaus",
    "hoisin sauce": "hoisinsaus", "tomato paste": "tomatenpuree", "tomato sauce": "tomatensaus", "marinara sauce": "marinarasaus",
    "vinegar": "azijn", "white vinegar": "witte azijn", "apple cider vinegar": "appelciderazijn", "red wine vinegar": "rodewijnazijn",
    "white wine vinegar": "wittewijnazijn", "balsamic vinegar": "balsamicoazijn", "rice vinegar": "rijstazijn",
    "lemon juice": "citroensap", "fresh lemon juice": "vers citroensap", "lime juice": "limoensap", "fresh lime juice": "vers limoensap",
    "lemon zest": "citroenrasp", "lime zest": "limoenrasp", "orange zest": "sinaasappelrasp", "orange juice": "sinaasappelsap",
    "chicken broth": "kippenbouillon", "chicken stock": "kippenbouillon", "beef broth": "runderbouillon", "beef stock": "runderbouillon",
    "vegetable broth": "groentebouillon", "vegetable stock": "groentebouillon", "bouillon cube": "bouillonblokje",
    "water": "water", "warm water": "lauw water", "cold water": "koud water", "ice water": "ijswater", "boiling water": "kokend water",
    "white wine": "witte wijn", "dry white wine": "droge witte wijn", "red wine": "rode wijn", "beer": "bier",
    # groente
    "onion": "ui", "onions": "uien", "yellow onion": "gele ui", "red onion": "rode ui", "white onion": "witte ui",
    "sweet onion": "zoete ui", "shallot": "sjalot", "shallots": "sjalotten", "garlic": "knoflook", "garlic clove": "teentje knoflook",
    "garlic cloves": "teentjes knoflook", "cloves garlic": "teentjes knoflook", "clove garlic": "teentje knoflook",
    "green onions": "lente-uitjes", "green onion": "lente-ui", "scallions": "lente-uitjes", "scallion": "lente-ui",
    "spring onions": "lente-uitjes", "leek": "prei", "leeks": "prei", "carrot": "wortel", "carrots": "wortels",
    "celery": "bleekselderij", "celery stalks": "stengels bleekselderij", "celery stalk": "stengel bleekselderij",
    "potato": "aardappel", "potatoes": "aardappels", "sweet potato": "zoete aardappel", "sweet potatoes": "zoete aardappels",
    "tomato": "tomaat", "tomatoes": "tomaten", "cherry tomatoes": "cherrytomaten", "grape tomatoes": "cherrytomaatjes",
    "canned tomatoes": "tomaten uit blik", "diced tomatoes": "tomatenblokjes", "crushed tomatoes": "gepureerde tomaten",
    "bell pepper": "paprika", "red bell pepper": "rode paprika", "green bell pepper": "groene paprika", "yellow bell pepper": "gele paprika",
    "jalapeño": "jalapeño", "jalapeno": "jalapeño", "chili pepper": "chilipeper", "zucchini": "courgette", "courgette": "courgette",
    "eggplant": "aubergine", "aubergine": "aubergine", "cucumber": "komkommer", "spinach": "spinazie", "baby spinach": "babyspinazie",
    "kale": "boerenkool", "lettuce": "sla", "romaine lettuce": "romainesla", "arugula": "rucola", "rocket": "rucola",
    "cabbage": "kool", "red cabbage": "rodekool", "broccoli": "broccoli", "cauliflower": "bloemkool", "mushrooms": "champignons",
    "cremini mushrooms": "kastanjechampignons", "button mushrooms": "champignons", "shiitake mushrooms": "shiitakes",
    "corn": "maïs", "sweet corn": "maïs", "corn kernels": "maïskorrels", "peas": "doperwten", "frozen peas": "diepvriesdoperwten",
    "green beans": "sperziebonen", "asparagus": "asperges", "avocado": "avocado", "pumpkin": "pompoen", "butternut squash": "flespompoen",
    "beet": "biet", "beets": "bieten", "radish": "radijs", "radishes": "radijsjes", "fennel": "venkel", "artichoke": "artisjok",
    "brussels sprouts": "spruitjes", "parsnip": "pastinaak", "turnip": "raap", "olives": "olijven", "capers": "kappertjes",
    "black beans": "zwarte bonen", "kidney beans": "kidneybonen", "chickpeas": "kikkererwten", "lentils": "linzen",
    "red lentils": "rode linzen", "white beans": "witte bonen", "cannellini beans": "cannellinibonen",
    # fruit
    "lemon": "citroen", "lemons": "citroenen", "lime": "limoen", "limes": "limoenen", "orange": "sinaasappel", "apple": "appel",
    "apples": "appels", "banana": "banaan", "bananas": "bananen", "ripe bananas": "rijpe bananen", "strawberries": "aardbeien",
    "blueberries": "bosbessen", "raspberries": "frambozen", "blackberries": "bramen", "cranberries": "cranberry's",
    "dried cranberries": "gedroogde cranberry's", "cherries": "kersen", "peaches": "perziken", "pear": "peer", "pears": "peren",
    "pineapple": "ananas", "mango": "mango", "raisins": "rozijnen", "dates": "dadels", "coconut": "kokos",
    "shredded coconut": "kokosrasp", "desiccated coconut": "kokosrasp", "coconut milk": "kokosmelk", "full-fat coconut milk": "volle kokosmelk",
    # noten en zaden
    "almonds": "amandelen", "sliced almonds": "amandelschaafsel", "slivered almonds": "amandelreepjes", "walnuts": "walnoten",
    "pecans": "pecannoten", "hazelnuts": "hazelnoten", "cashews": "cashewnoten", "peanuts": "pinda's", "pine nuts": "pijnboompitten",
    "pistachios": "pistachenoten", "peanut butter": "pindakaas", "creamy peanut butter": "smeuïge pindakaas", "tahini": "tahin",
    "sesame seeds": "sesamzaad", "chia seeds": "chiazaad", "flaxseed": "lijnzaad", "sunflower seeds": "zonnebloempitten",
    "pumpkin seeds": "pompoenpitten", "chocolate chip cookies": "chocolate chip cookies", "chocolate chip cookie": "chocolate chip cookie",
    "weeknight": "doordeweekse", "pulled pork": "pulled pork", "pulled chicken": "pulled chicken", "pulled beef": "pulled beef",
    "sliders": "sliders", "slider": "slider", "sprig of thyme": "takje tijm", "sprigs of thyme": "takjes tijm", "sprig of rosemary": "takje rozemarijn",
    "sprigs of rosemary": "takjes rozemarijn", "sprig thyme": "takje tijm", "nigella seeds": "nigellazaad", "nigella": "nigellazaad", "black cumin": "zwarte komijn",
    "black cumin seeds": "zwarte komijnzaad", "kalonji": "nigellazaad",
    # vlees en vis
    "chicken breast": "kipfilet", "chicken breasts": "kipfilets", "boneless skinless chicken breasts": "kipfilets",
    "chicken thighs": "kippendijen", "boneless skinless chicken thighs": "kippendijfilets", "chicken": "kip",
    "ground beef": "rundergehakt", "lean ground beef": "mager rundergehakt", "ground pork": "varkensgehakt", "ground turkey": "kalkoengehakt",
    "ground chicken": "kipgehakt", "minced beef": "rundergehakt", "beef": "rundvlees", "pork": "varkensvlees", "pork chops": "varkenskoteletten",
    "pork tenderloin": "varkenshaas", "bacon": "bacon", "pancetta": "pancetta", "ham": "ham", "sausage": "worst",
    "italian sausage": "Italiaanse worst", "chorizo": "chorizo", "lamb": "lamsvlees", "turkey": "kalkoen", "steak": "biefstuk",
    "salmon": "zalm", "salmon fillets": "zalmfilets", "shrimp": "garnalen", "prawns": "garnalen", "cod": "kabeljauw",
    "tuna": "tonijn", "canned tuna": "tonijn uit blik", "anchovies": "ansjovis", "tofu": "tofu", "firm tofu": "stevige tofu",
    # graan, pasta, rijst
    "rice": "rijst", "white rice": "witte rijst", "brown rice": "zilvervliesrijst", "basmati rice": "basmatirijst",
    "jasmine rice": "jasmijnrijst", "arborio rice": "risottorijst", "quinoa": "quinoa", "couscous": "couscous", "bulgur": "bulgur",
    "pasta": "pasta", "spaghetti": "spaghetti", "penne": "penne", "linguine": "linguine", "fettuccine": "fettuccine",
    "macaroni": "macaroni", "elbow macaroni": "macaroni", "lasagna noodles": "lasagnebladen", "lasagne sheets": "lasagnebladen",
    "egg noodles": "eiernoedels", "rice noodles": "rijstnoedels", "noodles": "noedels", "tortillas": "tortilla's",
    "flour tortillas": "tortilla's", "corn tortillas": "maïstortilla's", "bread": "brood", "sourdough bread": "zuurdesembrood",
    "hamburger buns": "hamburgerbroodjes", "pita bread": "pitabrood",
    # gereedschap en keuken (ook in de bereiding)
    "baking sheet": "bakplaat", "baking tray": "bakplaat", "sheet pan": "bakplaat", "rimmed baking sheet": "bakplaat met opstaande rand",
    "parchment paper": "bakpapier", "baking paper": "bakpapier", "aluminum foil": "aluminiumfolie", "plastic wrap": "huishoudfolie",
    "cling film": "huishoudfolie", "skillet": "koekenpan", "frying pan": "koekenpan", "saucepan": "steelpan", "dutch oven": "braadpan",
    "stockpot": "soeppan", "baking dish": "ovenschaal", "casserole dish": "ovenschaal", "loaf pan": "cakevorm", "springform pan": "springvorm",
    "muffin tin": "muffinvorm", "cake pan": "bakvorm", "mixing bowl": "mengkom", "stand mixer": "keukenmachine",
    "food processor": "keukenmachine", "blender": "blender", "whisk": "garde", "slotted spoon": "schuimspaan", "wire rack": "rooster",
    "cooling rack": "taartrooster", "broiler": "grill", "oven": "oven", "air fryer": "airfryer", "slow cooker": "slowcooker",
    "instant pot": "Instant Pot",
    # kip: wat er wel en niet aan zit, in gewoon Nederlands
    "skinless chicken breasts": "kipfilets", "skinless chicken breast": "kipfilet", "boneless chicken breasts": "kipfilets",
    "boneless skinless chicken breast": "kipfilet", "skinless boneless chicken breasts": "kipfilets",
    "skinless boneless chicken thighs": "kippendijfilets", "boneless chicken thighs": "kippendijfilets",
    "skinless chicken thighs": "kippendijen zonder vel", "bone-in chicken thighs": "kippendijen met bot",
    "bone-in, skin-on chicken thighs": "kippendijen met bot en vel", "bone-in skin-on chicken thighs": "kippendijen met bot en vel",
    "skin-on chicken thighs": "kippendijen met vel", "chicken drumsticks": "kippenpootjes", "chicken legs": "kippenbouten",
    "chicken wings": "kippenvleugels", "whole chicken": "hele kip",
    # ei
    "lightly beaten egg": "losgeklopt ei", "lightly beaten eggs": "losgeklopte eieren", "beaten egg": "losgeklopt ei",
    "beaten eggs": "losgeklopte eieren", "egg, lightly beaten": "ei, losgeklopt", "eggs, lightly beaten": "eieren, losgeklopt",
    "large egg, lightly beaten": "groot ei, losgeklopt", "large eggs, lightly beaten": "grote eieren, losgeklopt",
    "paper towels": "keukenpapier", "paper towel": "keukenpapier", "in a single layer": "in één laag",
    "skinless and boneless": "zonder vel en bot", "boneless and skinless": "zonder bot en vel",
    "boneless, skinless": "zonder bot en vel", "skinless, boneless": "zonder vel en bot",
}

# Bijzinnetjes achter een ingrediënt ("..., softened")
EN_NL_BIJ = {
    "softened": "zacht", "room temperature": "op kamertemperatuur", "at room temperature": "op kamertemperatuur",
    "melted": "gesmolten", "melted and cooled": "gesmolten en afgekoeld", "chopped": "gehakt", "finely chopped": "fijngehakt",
    "roughly chopped": "grof gehakt", "coarsely chopped": "grof gehakt", "minced": "fijngehakt", "finely minced": "fijngehakt",
    "diced": "in blokjes", "finely diced": "in kleine blokjes", "sliced": "in plakjes", "thinly sliced": "in dunne plakjes",
    "halved": "gehalveerd", "quartered": "in vieren", "peeled": "geschild", "peeled and diced": "geschild en in blokjes",
    "peeled and chopped": "geschild en gehakt", "grated": "geraspt", "freshly grated": "versgeraspt", "shredded": "geraspt",
    "crushed": "geplet", "beaten": "losgeklopt", "lightly beaten": "losgeklopt", "sifted": "gezeefd", "packed": "aangedrukt",
    "drained": "uitgelekt", "drained and rinsed": "uitgelekt en afgespoeld", "rinsed and drained": "afgespoeld en uitgelekt",
    "divided": "verdeeld", "to taste": "naar smaak", "optional": "optioneel", "for serving": "om te serveren",
    "for garnish": "ter garnering", "plus more for serving": "plus extra om te serveren", "cold": "koud", "cubed": "in blokjes",
    "cut into cubes": "in blokjes", "cut into pieces": "in stukjes", "juiced": "geperst", "zested": "geraspt (de schil)",
    "zested and juiced": "schil geraspt en sap geperst", "trimmed": "schoongemaakt", "toasted": "geroosterd", "cooked": "gekookt",
    "thawed": "ontdooid", "frozen": "diepvries", "fresh": "vers", "warm": "lauw", "large": "groot", "small": "klein", "medium": "middelgroot",
    "stems removed": "steeltjes verwijderd", "seeds removed": "zaadjes verwijderd", "seeded": "zaadjes verwijderd",
    "deseeded": "zaadjes verwijderd", "pitted": "ontpit", "skin on": "met vel", "skinless": "zonder vel", "boneless": "zonder bot",
}

# Tussenkopjes
KOPJES_NL = {
    "ingredients": "Ingrediënten", "instructions": "Bereiding", "directions": "Bereiding", "method": "Bereiding",
    "for the dough": "Voor het deeg", "for the sauce": "Voor de saus", "for the filling": "Voor de vulling",
    "for the topping": "Voor de topping", "for the frosting": "Voor de glazuurlaag", "for the glaze": "Voor het glazuur",
    "for the dressing": "Voor de dressing", "for the marinade": "Voor de marinade", "for the crust": "Voor de bodem",
    "for the cake": "Voor de cake", "for the salad": "Voor de salade", "for serving": "Om te serveren", "to serve": "Om te serveren",
    "for garnish": "Ter garnering", "garnish": "Garnering", "topping": "Topping", "toppings": "Toppings", "sauce": "Saus",
    "dough": "Deeg", "filling": "Vulling", "frosting": "Glazuur", "glaze": "Glazuur", "dressing": "Dressing", "marinade": "Marinade",
    "crust": "Bodem", "notes": "Tips", "equipment": "Benodigdheden",
    "bake": "Bakken", "baking": "Bakken", "to bake": "Bakken", "cook": "Koken", "cooking": "Koken", "prep": "Voorbereiding",
    "preparation": "Voorbereiding", "to prepare": "Voorbereiding", "assembly": "Samenstellen", "assemble": "Samenstellen",
    "to assemble": "Samenstellen", "serve": "Serveren", "serving": "Serveren", "storage": "Bewaren", "to store": "Bewaren",
    "make ahead": "Vooraf maken", "batter": "Beslag", "for the batter": "Voor het beslag", "icing": "Glazuur",
    "for the icing": "Voor het glazuur", "base": "Bodem", "for the base": "Voor de bodem", "for the meat": "Voor het vlees",
    "for the chicken": "Voor de kip", "for the rice": "Voor de rijst", "for the vegetables": "Voor de groenten",
    "for the pasta": "Voor de pasta", "for the soup": "Voor de soep", "for the salsa": "Voor de salsa", "for the cream": "Voor de room",
    "for the syrup": "Voor de siroop", "for the pastry": "Voor het deeg", "for the meatballs": "Voor de gehaktballen",
    "salad": "Salade", "rice": "Rijst", "vegetables": "Groenten", "meat": "Vlees", "soup": "Soep", "cake": "Cake",
    "pastry": "Deeg", "syrup": "Siroop", "cream": "Room", "whipped cream": "Slagroom", "garnishes": "Garnering",
    "optional": "Optioneel", "optional toppings": "Toppings (optioneel)", "for decoration": "Ter decoratie", "decoration": "Decoratie",
}

# Bekende fouten van het vertaalmodel (na vertaling, Nederlands). Gevonden met lab/termen.py op echte recepten.
def _zelfde_hoofdletter(oud, nieuw):
    return nieuw[:1].upper() + nieuw[1:] if oud[:1].isupper() else nieuw


def _vervang(nieuw):
    return lambda m: _zelfde_hoofdletter(m.group(0), nieuw)


_VUUR = {"lage": "laag", "zachte": "laag", "hoge": "hoog", "sterke": "hoog", "middelhoge": "middelhoog", "medium-hoge": "middelhoog",
         "medium hoge": "middelhoog", "medium-high": "middelhoog", "medium": "matig", "matige": "matig", "middelmatige": "matig",
         "middelgrote": "matig", "gemiddelde": "matig", "middellage": "laag tot matig", "medium-lage": "laag tot matig"}

NL_CORRECTIES = [
    # termen
    (r"\bbloem voor alle doeleinden\b", "bloem"), (r"\bmeel voor alle doeleinden\b", "bloem"), (r"\balzijdige bloem\b", "bloem"),
    (r"\buniversele bloem\b", "bloem"), (r"\bkoosjer ?zout\b", "grof zout"), (r"\bkosher zout\b", "grof zout"),
    (r"\bperkament ?papier\b", "bakpapier"), (r"\bmet perkament beklede\b", "met bakpapier beklede"), (r"\bperkament\b", "bakpapier"),
    (r"\bbakvel\b", "bakplaat"), (r"\bbakblad\b", "bakplaat"), (r"\bbak ?soda\b", "zuiveringszout"), (r"\bbakken frisdrank\b", "zuiveringszout"),
    (r"\bmaïszetmeel\b", "maizena"), (r"\bmaiszetmeel\b", "maizena"), (r"\bzware (?:slag)?room\b", "slagroom"), (r"\bzware crème\b", "slagroom"),
    (r"\bkookspray\b", "bakspray"), (r"\bkoriander ?bladeren\b", "korianderblaadjes"), (r"\bgroene uien\b", "lente-uitjes"),
    (r"\bkruidnagels? (?:van )?knoflook\b", "teentjes knoflook"), (r"\bknoflookkruidnagels?\b", "teentjes knoflook"),
    (r"\bbel ?pepers?\b", "paprika"), (r"\bpaprika peper\b", "paprika"), (r"\bhalf-en-half\b", "koffieroom"), (r"\beierwas\b", "losgeklopt ei"),
    (r"\bpluizig\b", "luchtig"), (r"\bkwarktaart\b", "cheesecake"), (r"\bkippenbouillon bouillon\b", "kippenbouillon"),
    # werkwoorden die Engels bleven of letterlijk vertaald zijn
    (r"\bwhisk(?:en|t)?\b", _vervang("klop")), (r"\bbeat\b", _vervang("klop")), (r"\bseared\b", "dichtgeschroeid"),
    (r"\bsear\b", _vervang("schroei dicht")), (r"\b[Tt]ransfer(?:eer)? naar\b", _vervang("doe over in")),
    (r"\b[Tt]ransfer(?:eer)?\b", _vervang("doe over")), (r"\b(?:[Pp]oets|[Bb]orstel)\b", _vervang("bestrijk")),
    (r"\bgeborsteld\b", "bestreken"), (r"\bborstelen\b", "bestrijken"), (r"\bmet een motregen(?: van)?\b", "met een scheutje"),
    (r"\been motregen(?: van)?\b", "een scheutje"), (r"\bmotregen(?:t|en)?\b", _vervang("besprenkel")),
    (r"\b[Gg]ooi (?=samen|met|om|alles|ze|het|de|door elkaar|tot)", _vervang("hussel ")), (r"\bgegooid\b", "gehusseld"),
    (r"\bom (?:te )?(?:jassen|jas|coaten|bekleden)\b", "zodat alles bedekt is"), (r"\b[Zz]ift\b", _vervang("zeef")),
    (r"\bgezift\b", "gezeefd"), (r"\bziften\b", "zeven"), (r"\b[Cc]r[eè]me de boter\b", _vervang("klop de boter")),
    (r"\bde boter (te )?cremeren\b", r"de boter romig \1kloppen"), (r"\b[Cc]remeer\b", _vervang("klop")),
    (r"\b[Dd]ompel (.{1,40}?) af\b", lambda m: _zelfde_hoofdletter(m.group(0), f"giet {m.group(1)} af")),
    (r"\b([Ll])ijn (een|de|het|twee|drie|vier|\d+|je|uw|jouw|elke|alle) ", lambda m: ("B" if m.group(1) == "L" else "b") + f"ekleed {m.group(2)} "),
    (r"\b([Vv])ouw (?:voorzichtig |zachtjes )?in (.{2,80}?)([.;]|$)", lambda m: ("S" if m.group(1) == "V" else "s") + f"patel {m.group(2)} erdoor{m.group(3)}"),
    (r"\b[Vv]erspreid\b", _vervang("verdeel")),
    (r"\b([Bb])estrijk (?:de |het )?(?:losgeklopt ei|eierwas) over (.{2,60}?)([.;]|$)", lambda m: f"{m.group(1)}estrijk {m.group(2)} met losgeklopt ei{m.group(3)}"),
    (r"\b(serveer|dien)( \w+)? (warm|koud)e? of (?:op )?kamertemperatuur\b", lambda m: f"{'Serveer' if m.group(1)[0].isupper() else 'serveer'}{m.group(2) or ''} {m.group(3)} of op kamertemperatuur"),
    (r"\b(?:het|de) laken\b", "de bakplaat"), (r"\((?:fan|ventilator)\)", "(hetelucht)"),
    (r"\b([Vv])oorverwarm (de|je|uw) oven (?:tot|op|naar|bij) ", lambda m: ("V" if m.group(1) == "V" else "v") + f"erwarm {m.group(2)} oven voor op "),
    (r"\b([Rr])oer tot (?:je|u) (?:wilt|verwelkt bent|verwelkt)\b", lambda m: m.group(1) + "oer tot het geslonken is"),
    (r"\b[Ss]eizoen (?=met|naar|het|de|elk|alles|goed|royaal|licht)", _vervang("breng op smaak ")),
    (r"\b(?:brouw(?:en|t)?)\b", lambda m: _zelfde_hoofdletter(m.group(0), "grillen" if m.group(0).lower().endswith("en") else "grill")),
    (r"\b([Bb])evestig (.{2,50}?) met (bakpapier|aluminiumfolie|folie)\b", lambda m: f"{m.group(1)}ekleed {m.group(2)} met {m.group(3)}"),
    (r"\bverslaan\b", "kloppen"), (r"\b[Vv]ersla\b", _vervang("klop")), (r"\b[Aa]fvoeren\b", _vervang("giet af")),
    (r"\bsaaien\b", "fruiten"), (r"\b[Gg]ooi naar de jas\b", _vervang("hussel zodat alles bedekt is")), (r"\bkapers\b", "kappertjes"),
    (r"\b(?:een )?beregening(?: van)?\b", "een scheutje"), (r"\bbotermelk\b", "karnemelk"), (r"\bbloemblaadjes\b", "roosjes"),
    (r"\bde boter te crème\b", "de boter romig te kloppen"), (r"\b[Cc]rème (boter en (?:de )?suiker)\b", lambda m: _zelfde_hoofdletter(m.group(0), f"klop {m.group(1)}")),
    (r"\b[Bb]ezink in\b", _vervang("giet geleidelijk")),
    (r"\b[Dd]ruppel (.{0,20}?)af\b", lambda m: _zelfde_hoofdletter(m.group(0), f"laat {m.group(1)}uitlekken")),
    (r"\b[Bb]eregen\b", _vervang("besprenkel")), (r"\bbroil(?:en)?\b", "grill"), (r"\bpierce\b", "prik"),
    (r"\b([Gg])ooi (.{1,40}?) (?=met|in|door)", lambda m: ("H" if m.group(1) == "G" else "h") + f"ussel {m.group(2)} "),
    (r"\bdonkergouden bruin\b", "donker goudbruin"), (r"\bgouden ?bruine\b", "goudbruine"), (r"\bgouden ?bruin\b", "goudbruin"),
    (r"\b[Vv]oorverwarm(?:en)? (?:de |je |uw )?oven (?:op|tot|naar|bij) ", _vervang("verwarm de oven voor op ")),
    (r"(°\s?C|° C)\s*(?:ventilator|fan)\b", r"\1 hetelucht"), (r"\bgehakt (knoflook|ui|sjalot|peterselie|koriander|bieslook)\b", r"gehakte \1"),
    (r"(?:^|(?<=[.!?]\s))Zoet\b(?= \d|,| tot| gedurende| ongeveer| een| de| het)", "Fruit"), (r"\bgarnering met\b", "garneer met"),
    (r"\b[Bb]elijn\b", _vervang("bekleed")), (r"\bhalf en half\b", "koffieroom"), (r"\bbekers\b", "kopjes"), (r"\bbeker\b", "kopje"),
    (r"\bbakken soda\b", "zuiveringszout"), (r"\ball-purpose bloem\b", "bloem"),
    (r"\b[Gg]rate\b", _vervang("rasp")), (r"\b[Ww]rap\b", _vervang("wikkel")),
    # Samenstellingen schrijf je aan elkaar: "chocolade cake" -> "chocoladecake"
    (r"\b(chocolade|appel|citroen|kaas|room|boter|pinda|kokos|amandel|wortel|aardbeien|bosbessen|frambozen)"
     r" (cake|taart|saus|mousse|koekjes|koekje|reep|repen|stukjes|schilfers|crème|roomijs|melk|pasta|soep|salade|brood)\b", r"\1\2"),
    (r",\s*verzacht\b", ", zacht"), (r"\bverzachte (boter|roomboter|roomkaas)\b", r"zachte \1"),
    # "Voeg peterselie." mist het tweede deel van het werkwoord
    (r"(?<!\w)(Voeg (?:(?!toe\b|bij\b|samen\b)[^\s,.!?;:]+ ){0,4}(?!toe\b|bij\b|samen\b)[^\s,.!?;:]+)(?=[.!?]|$)", r"\1 toe"),
    (r"(\d)\s*degrees\s*C(?:elsius)?\b", r"\1 °C"), (r"(\d)\s*degrees\s*F(?:ahrenheit)?\b", r"\1 °F"),
    (r"(\d{3})\s*degrees\b", r"\1 graden"), (r"\btijmstrengen\b", "takjes tijm"), (r"\btijmstreng\b", "takje tijm"),
    (r"\brozemarijnstreng\b", "takje rozemarijn"), (r"\bkop-?ui\b", "ui"), (r"\bin pucks\b", "in plakjes"),
    (r"\brode en groene pepers?\b", "rode en groene paprika"), (r"\bgroene en rode pepers?\b", "groene en rode paprika"),
    # vuur en temperatuur
    (r"\b(?:op|over|bij|met|in|naar|tot)(?: een)? (lage|hoge|middelhoge|medium[- ]?hoge|medium-high|medium|matige|middelmatige|middelgrote|gemiddelde|middellage|medium-lage|zachte|sterke) (?:warmte|hitte|vuur)\b",
     lambda m: f"op {_VUUR.get(m.group(1).lower(), m.group(1))} vuur"),
    (r"\b(?:uit|van) de (?:hitte|warmte)\b", "van het vuur"), (r"\b[Vv]erwijder (.{0,30}?)van het vuur\b", lambda m: _zelfde_hoofdletter(m.group(0), f"haal {m.group(1)}van het vuur")),
    (r"\b(?:om|naar|bij) (?=\d{2,3}\s?(?:°|degrees|graden))", "op "), (r"\bvoor (?=\d+(?:\s?[-–]\s?\d+)? (?:minuten|minuut|uur|seconden)\b)", ""),
    (r"\btot (goed |net |volledig )?gecombineerd\b", lambda m: f"tot alles {m.group(1) or ''}gemengd is"), (r"\bgecombineerd\b", "gemengd"),
    # kip, ei en vormen (gemeld: "huidloze kip", "licht geslagen ei", "vorm in cilindrische vormen")
    (r"\b(?:botloze?|ontbeende?|beenloze?) (?:en )?(?:huidloze?|velloze?) (\w+)", r"\1 zonder bot en vel"),
    (r"\b(?:huidloze?|velloze?) (?:en )?(?:botloze?|ontbeende?|beenloze?) (\w+)", r"\1 zonder bot en vel"),
    (r"\b(?:huidloze?|velloze?|huidloos|velloos) (?!(?:en|of|met|zonder)\b)(\w+)", r"\1 zonder vel"),
    (r"\b(?:botloze?|beenloze?) (?!(?:en|of|met|zonder)\b)(\w+)", r"\1 zonder bot"),
    (r"\b(?:huidloos|velloos)\b", "zonder vel"), (r"\b(kip\w*|kippen\w*) zonder huid\b", r"\1 zonder vel"),
    (r"\b([Ll])icht(?:jes)? geslagen (ei|eidooier|eiwit)\b", lambda m: ("L" if m.group(1) == "L" else "l") + f"osgeklopt {m.group(2)}"),
    (r"\b([Ll])icht(?:jes)? geslagen (eieren|eidooiers|eiwitten)\b", lambda m: ("L" if m.group(1) == "L" else "l") + f"osgeklopte {m.group(2)}"),
    (r"\bgeslagen (ei|eidooier)\b", r"losgeklopt \1"), (r"\bgeslagen (eieren|eidooiers)\b", r"losgeklopte \1"),
    (r"\b(eieren|ei|eidooiers?), (?:licht(?:jes)? )?geslagen\b", r"\1, losgeklopt"),
    (r"\b([Nn])eem (het|de) ([\w-]+) en vorm (?:er |het )?", lambda m: ("V" if m.group(1) == "N" else "v") + f"orm {m.group(2)} {m.group(3)} "),
    (r"\b(?:in|tot|als) (?:cilinders|cilindrische vormen|cilindervormen|cilindervormige rolletjes|logs|stammen|stammetjes|blokken)\b",
     "tot langwerpige rolletjes"),
    (r"\b([Vv]orm [^.,;]{1,40}?) in (een|twee|drie|vier|\d+) (bal|ballen|balletjes|bol|bollen|rol|rollen|ring|ringen|schijf|schijven|worst|worstjes)\b",
     r"\1 tot \2 \3"),
    (r"\brundvleesmengsel\b", "gehaktmengsel"), (r"\bgehaktbalen\b", "gehaktballen"),
    (r"\b[Oo]ntglazuur (de |het |je )?(\w+)", lambda m: _zelfde_hoofdletter(m.group(0), f"blus {m.group(1) or ''}{m.group(2)} af")),
    (r"\bontglazen\b", "afblussen"),
    (r"\b[DdKk](?:eeg|ep|lop|ab) (.{1,30}?) droog met papieren handdoek(?:en|jes)?\b", lambda m: _zelfde_hoofdletter(m.group(0), f"dep {m.group(1)} droog met keukenpapier")),
    (r"\b[Dd]eeg (.{1,30}?) droog\b", lambda m: _zelfde_hoofdletter(m.group(0), f"dep {m.group(1)} droog")),
    (r"\bpapieren (?:keuken)?handdoek(?:en|jes)?\b", "keukenpapier"),
    (r"\b(?:[Kk]eer|[Bb]reng|[Kk]om) (?:het |ze |alles |de schaal )?terug (?:naar|in) de oven\b", lambda m: _zelfde_hoofdletter(m.group(0), "zet terug in de oven")),
    (r"\btot bubbelig\b", lambda m: "tot het schuimig is" if re.search(r"\b(?:[Kk]lop|[Ss]la|[Mm]ix|[Mm]eng)", m.string[:m.start()])
     else "tot het borrelt"),
    (r"\bbubbelig\b", lambda m: "schuimig" if re.search(r"\b(?:[Kk]lop|[Ss]la|[Mm]ix|[Mm]eng)", m.string[:m.start()]) else "borrelend"),
    (r"\b([Kk])lop in (de|het) (\w+)(?=[.;]|$| en (?:laat|sudder|kook|bak|breng|roer|zet|verwarm)\w*| tot\b)", r"\1lop \2 \3 erdoor"),
    (r"\b([Rr])oer in (de|het) (\w+)(?=[.;]|$| en (?:laat|sudder|kook|bak|breng|zet|verwarm)\w*| tot\b)", r"\1oer \2 \3 erdoor"),
    (r"\b(tot (?:het )?(?:borrelt|borrelend is|goudbruin|knapperig)) en gouden(?=[.,;]|$)", r"\1 en goudbruin is"),
    (r"\ben sudderen\b", "en laat sudderen"), (r"\bvoor (?:het )?besprenkel(?:en|ing)?\b", "om te besprenkelen"),
    (r"\bin een enkele laag\b", "in één laag"), (r"\bde bereide (schaal|ovenschaal|bakplaat|bakvorm|vorm|pan|taartvorm|cakevorm)\b", r"de voorbereide \1"),
    (r",? dan plaats (?=in |op )", ", en leg ze dan "),
    (r"\b(en |dan )?([Ss])meer(?:t)? (een|de|het|je) ([^.,;]{1,50}?) (licht|goed|royaal)(?=[.,;]|$| en\b)",
     lambda m: f"{m.group(1) or ''}{'V' if m.group(2) == 'S' and not m.group(1) else 'v'}et {m.group(3)} {m.group(4)} {m.group(5)} in"),
    (r"\b[Gg]emakkelijk(?:e)? doordeweekse\b", lambda m: _zelfde_hoofdletter(m.group(0), "makkelijke doordeweekse")),
    (r"\bcitroen kip\b", "citroenkip"),
    (r"\b(rolletjes|reepjes|stukken|stukjes|staafjes|worstjes) ongeveer (\S+ (?:inches|inch|cm)) (?:lang|dik)\b", r"\1 van ongeveer \2"),
    (r"\b([Bb])edek en\b", lambda m: ("D" if m.group(1) == "B" else "d") + "ek af en"), (r", bedek(?= en|[.,;]|$)", ", dek af"),
    (r"\bdoorgekookt\b", "gaar"),
    (r"\bschraap (?:eventuele |alle |de )?(?:gebruinde |bruine |aangebakken |aangebrande )?stukjes (?:van onderaf|van de bodem|vanaf de bodem)(?: op| los)?",
     "schraap de aanbaksels los van de bodem"),
    # bebloemd werkblad
    (r"\b(?:royaal |licht |goed |ruim )?(?:gemalen|bebloemde|gebloemde|meelde|bemeelde|met meel bestoven) (werk(?:oppervlak|blad)|aanrecht|oppervlak)\b",
     r"met bloem bestoven \1"),
]

# Duits -> Nederlands (rechtstreeks model; alleen vaste termen)
DE_NL = {
    "mehl": "bloem", "weizenmehl": "tarwebloem", "zucker": "suiker", "puderzucker": "poedersuiker", "backpulver": "bakpoeder",
    "natron": "zuiveringszout", "speisestärke": "maizena", "butter": "boter", "sahne": "room", "schlagsahne": "slagroom",
    "quark": "kwark", "schmand": "zure room", "milch": "melk", "eier": "eieren", "ei": "ei", "salz": "zout", "pfeffer": "peper",
    "zwiebel": "ui", "zwiebeln": "uien", "knoblauch": "knoflook", "knoblauchzehe": "teentje knoflook", "knoblauchzehen": "teentjes knoflook",
    "frühlingszwiebeln": "lente-uitjes", "lauchzwiebeln": "lente-uitjes", "zucchini": "courgette", "paprikaschote": "paprika",
    "hackfleisch": "gehakt", "rinderhackfleisch": "rundergehakt", "petersilie": "peterselie", "schnittlauch": "bieslook",
    "olivenöl": "olijfolie", "öl": "olie", "brühe": "bouillon", "gemüsebrühe": "groentebouillon", "hefe": "gist",
    "zitrone": "citroen", "vanillezucker": "vanillesuiker", "backpapier": "bakpapier", "backofen": "oven",
}

# Vertalingen van de woordenlijst per taalpaar
def _vormen(woorden, engels):
    """Alle vormen van een woord (spaties) of van een woordgroep (gescheiden door |) naar één Engelse term."""
    return {w.strip(): engels for w in (woorden.split("|") if "|" in woorden else woorden.split()) if w.strip()}


# Woorden die een model naar het Engels aantoonbaar verkeerd vertaalt (pl-en maakt van czarnuszka een scheldwoord,
# van głąb "idiot"). Deze worden vooraf vastgezet, met alle verbuigingen.
NAAR_EN_VAST = {
    "pl": {**_vormen("czarnuszka czarnuszki czarnuszkę czarnuszką czarnuszce czarnuszek", "nigella seeds"),
           **_vormen("głąb głąba głąbem głąbie głąby głąbów", "stalk"),
           **_vormen("oliwa oliwy oliwę oliwą oliwie", "olive oil"),
           **_vormen("oliwa z oliwek|oliwy z oliwek|oliwę z oliwek|oliwą z oliwek", "olive oil"),
           **_vormen("oliwa z pierwszego tłoczenia|oliwy z pierwszego tłoczenia|oliwę z pierwszego tłoczenia|oliwą z pierwszego tłoczenia",
                     "extra virgin olive oil"),
           **_vormen("ciasto ciasta cieście", "dough")},
    "ru": {**_vormen("тесто теста тесту тестом тесте", "dough"),
           **_vormen("нигелла нигеллы нигеллу чернушка чернушки чернушку", "nigella seeds")},
    "uk": {**_vormen("тісто тіста тісту тістом тісті", "dough"),
           **_vormen("чорнушка чорнушки чорнушку", "nigella seeds")},
    "cs": _vormen("černucha černuchy černuchu", "nigella seeds"),
    "hu": _vormen("feketekömény feketeköményt feketeköménnyel", "nigella seeds"),
    "tr": _vormen("çörek otu|çörekotu|çörek otunu|çörekotunu", "nigella seeds"),
}

LIJSTEN = {("en", "nl"): EN_NL, ("de", "nl"): DE_NL, **{(taal, "en"): lijst for taal, lijst in NAAR_EN_VAST.items()}}
BIJ = {("en", "nl"): EN_NL_BIJ}
KOPJES = {("en", "nl"): KOPJES_NL}


def _sleutel(t):
    t = t.strip().lower()
    t = re.sub(r"\s+", " ", t)
    return t.strip(" .:;*")


def _hoofdletter(bron, uit):
    if bron[:1].isupper() and uit[:1].islower():
        return uit[:1].upper() + uit[1:]
    return uit


def vaste_vertaling(tekst, bron, doel):
    """Kort stukje tekst dat in de woordenlijst staat? Dan meteen die vertaling (zonder model)."""
    if len(tekst) > 120:
        return None
    lijst = LIJSTEN.get((bron, doel))
    if not lijst:
        return None
    k = _sleutel(tekst)
    kop = KOPJES.get((bron, doel), {})
    if k in kop:
        return kop[k] + (":" if tekst.rstrip().endswith(":") else "")
    if k in lijst:
        return _hoofdletter(tekst, lijst[k])
    # "unsalted butter, softened" / "garlic, minced"
    bij = BIJ.get((bron, doel), {})
    if "," in k:
        hoofd, rest = k.split(",", 1)
        rest = rest.strip()
        if hoofd.strip() in lijst and rest in bij:
            return _hoofdletter(tekst, f"{lijst[hoofd.strip()]}, {bij[rest]}")
    # "(optional)" en dergelijke achteraan
    m = re.match(r"^(.*?)\s*\((optional|to taste|for serving|for garnish|divided)\)$", k)
    if m and m.group(1) in lijst:
        return _hoofdletter(tekst, f"{lijst[m.group(1)]} ({bij[m.group(2)]})")
    return None


# ----------------------------------------------------------------------------- beschermen met codes

# Alleen maten die een vertaler kan verknoeien ("8 ounces" -> "8 ons", maar een Nederlands ons is 100 gram).
# Lepels en kopjes mag het model gewoon vertalen ("eetlepels", "kopjes"): die kent de omrekenaar ook.
_GETAL = r"(?:\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?|\d+\s*/\s*\d+|\d+\s+\d+/\d+|[½¼¾⅓⅔⅛]|\d+[½¼¾⅓⅔⅛])"
_EENHEID = (r"(?:ounces?|oz|pounds?|lbs?|fl\.? ?oz|pints?|quarts?|gallons?|sticks?"
            r"|grams?|g|kg|kilograms?|ml|milliliters?|millilitres?|l|liters?|litres?|cl|dl|inch(?:es)?|cm|mm"
            r"|°\s?[CF]|º\s?[CF]|degrees?(?:\s+[CF](?:ahrenheit|elsius)?)?)")
_MAAT = re.compile(rf"(?<![\w/]){_GETAL}\s*-?\s*{_EENHEID}(?![a-zA-Z])", re.I)

_BREUKGETAL = re.compile(r"(?<![\w/])(?:\d+\s+)?(?:\d+\s*/\s*\d+|[½¼¾⅓⅔⅛⅜⅝⅞])(?![\w/])")

# Losse woorden die het model vaak verkeerd doet; meerwoordige termen uit de lijst worden altijd beschermd.
_LASTIG = """cornstarch cornflour cilantro zucchini zucchinis eggplant eggplants scallion scallions skillet skillets broiler
parchment arugula chickpeas shallot shallots molasses panko sriracha tahini half-and-half nigella kalonji flour weeknight""".split()
_EXTRA_EN_NL = {"scallion whites": "het wit van de lente-uitjes", "scallion greens": "het groen van de lente-uitjes",
                "parchment": "bakpapier", "skillets": "koekenpannen", "zucchinis": "courgettes", "eggplants": "aubergines",
                "cheesecake": "cheesecake", "egg wash": "losgeklopt ei", "cream cheese frosting": "roomkaasglazuur",
                "ice bath": "ijsbad", "work surface": "werkblad", "rimmed baking sheets": "bakplaten met opstaande rand",
                "baking sheets": "bakplaten", "sheet pans": "bakplaten", "mixing bowls": "mengkommen", "saucepans": "steelpannen"}
_HET = set("""zout zuiveringszout bakpapier water meel deeg bladerdeeg filodeeg kruimeldeeg vlees rundvlees varkensvlees lamsvlees
paneermeel citroensap limoensap sinaasappelsap bakpoeder zeezout tafelzout volkorenmeel amandelmeel broodmeel kokosmeel roggemeel
speltmeel cacaopoeder kerriepoeder chilipoeder paprikapoeder knoflookpoeder uienpoeder gemberpoeder sesamzaad chiazaad lijnzaad
bakvet ei eiwit rooster werkblad ijsbad wit groen vanille-extract gehakt rundergehakt varkensgehakt kipgehakt kalkoengehakt""".split())
_BESCHERM_CACHE = {}


def _bescherm_lijst(bron, doel):
    lijst = dict(LIJSTEN.get((bron, doel)) or {})
    if (bron, doel) == ("en", "nl"):
        lijst.update(_EXTRA_EN_NL)
        termen = [t for t in lijst if " " in t or "-" in t or t in _LASTIG or t in _EXTRA_EN_NL]
    elif doel == "en":
        termen = list(lijst)  # bewust gekozen probleemwoorden: altijd vastzetten
    else:
        termen = [t for t in lijst if " " in t]
    termen.sort(key=len, reverse=True)
    if not termen:
        return None, lijst
    return re.compile(r"(?<![\w-])(" + "|".join(re.escape(t) for t in termen) + r")(?![\w-])", re.I), lijst


def _code(i):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXY"
    return "ZZ" + (letters[i] if i < 25 else "Z" + letters[(i - 25) % 25])


def voorbewerk(zin, bron, doel, termen=True):
    """Maten en vaste termen vervangen door codes (ZZA, ZZB, ...) die het model ongemoeid laat (99,5% komt terug).
    Geeft (tekst, lijst van (code, vervanging)) terug."""
    beschermd = []

    def maat(m):
        code = _code(len(beschermd))
        beschermd.append((code, m.group(0)))
        return code

    tekst = zin
    if os.environ.get("RECIPAI_VERTALER_BESCHERM", "1") == "1":
        tekst = _MAAT.sub(maat, tekst)
        # Breuken altijd: het model maakt van "½" anders soms "1 2" of "1-4"
        tekst = _BREUKGETAL.sub(maat, tekst)
    if termen and os.environ.get("RECIPAI_VERTALER_VOOR", "1") == "1":
        if (bron, doel) not in _BESCHERM_CACHE:
            _BESCHERM_CACHE[(bron, doel)] = _bescherm_lijst(bron, doel)
        rx, lijst = _BESCHERM_CACHE[(bron, doel)]
        if rx is not None:
            def term(m):
                code = _code(len(beschermd))
                doelterm = lijst[m.group(0).lower()]
                begin = m.start() == 0 or tekst[:m.start()].rstrip().endswith((".", ":", "!", "?"))
                if m.group(0)[:1].isupper() and doelterm[:1].islower() and begin:
                    doelterm = doelterm[:1].upper() + doelterm[1:]
                beschermd.append((code, doelterm))
                return code
            tekst = rx.sub(term, tekst)
    return tekst, beschermd


_SCHELD = re.compile(r"\b(?:nigg(?:er|a)s?|nikkers?|negers?|negerin|kaffers?|kankerlijer|mongool|spleetogen|spleetoog|hoer(?:en)?|kut|fuck\w*|shit)\b", re.I)

_BREUK = {"1⁄2": "½", "1⁄4": "¼", "3⁄4": "¾", "1⁄3": "⅓", "2⁄3": "⅔", "1⁄8": "⅛", "3⁄8": "⅜", "5⁄8": "⅝", "7⁄8": "⅞"}


class Mislukt(Exception):
    """De vertaling van een zin is onbruikbaar (ontspoord of ongepast); de vertaler kiest dan een ander model of het origineel."""


class CodeKwijt(Exception):
    """Het model heeft een beschermcode veranderd; de zin wordt dan opnieuw vertaald zonder codes."""


def nabewerk(vertaling, beschermd, origineel, bron, doel):
    uit = vertaling
    for code, vervanging in beschermd:
        m = re.search(rf"\b{code}\b", uit) or re.search(rf"{code[:2]}\s?{code[2:]}", uit, re.I)
        if not m:
            raise CodeKwijt(code)
        voor = uit[:m.start()]
        if doel == "nl" and vervanging.split(" ")[-1].lower() in _HET:
            voor = re.sub(r"\b([Dd])e\s+$", lambda mm: ("H" if mm.group(1) == "D" else "h") + "et ", voor)
        uit = voor + vervanging + uit[m.end():]
    # Het model schrijft ½ als 1⁄2 (breukstreep); terugzetten
    uit = re.sub(r"(\d)\s?(\d⁄\d)", lambda m: m.group(1) + " " + _BREUK.get(m.group(2), m.group(2).replace("⁄", "/")), uit)
    uit = re.sub(r"\d⁄\d", lambda m: _BREUK.get(m.group(0), m.group(0).replace("⁄", "/")), uit)
    if doel == "nl":
        for patroon, goed in _NL_CORR:
            uit = patroon.sub(goed, uit)
    uit = re.sub(r"\s+([,.;:!?])", r"\1", uit)
    uit = re.sub(r"\s{2,}", " ", uit).strip()
    # Nooit een scheldwoord doorlaten (een model kan bijv. "nigella" verkeerd omzetten)
    if _SCHELD.search(uit) and not _SCHELD.search(origineel):
        raise Mislukt("ongepast")
    # Model ontspoord (veel te lang, herhalingen)?
    if len(uit) > 4 * len(origineel) + 40 or re.search(r"(\b\w+\b)(?:\W+\1\b){4,}", uit):
        raise Mislukt("ontspoord")
    return _hoofdletter(origineel, uit)


# Woorden die in een Nederlandse vertaling niet horen (het model liet ze in het Engels staan)
_ENGELS = set("""the and with until whisk skillet saucepan drain season stir add bake cook heat pour place remove serve cover simmer
boil chop slice melt combine beat fold sprinkle toss transfer cool into onto about minutes large small medium bowl sheet tray
preheat aside together evenly golden brown each then while when this that from your should will lightly gently remaining
mixture batter dough cubed diced minced sliced chopped shredded grated drained rinsed softened melted divided optional
tablespoon tablespoons teaspoon teaspoons cup cups bone-in boneless skinless sprigs cloves pinch dash grate wrap""".split())


# Welke Nederlandse woorden horen bij een Engelse keukenterm? Om per zin de beste vertaling te kiezen.
_TERM_NL = [(re.compile(e, re.I), re.compile(n, re.I)) for e, n in [
    (r"\bwhisk", r"klop|garde|roer|meng"), (r"\btoss", r"hussel|schep|meng|bedek"), (r"\bbrush", r"bestrijk|insmeer|kwast"),
    (r"\bdrizzle", r"besprenkel|sprenkel|scheutje|druppel"), (r"\bfloured\b", r"bloem"), (r"\bfold (?:in|through)\b", r"spatel|schep|voorzichtig"),
    (r"\bsimmer", r"sudder|zacht|pruttel|laag vuur"), (r"\bsaut[ée]", r"fruit|bak|sauteer|smoor|sauté"), (r"\bset aside\b", r"apart|opzij"),
    (r"\bpreheat", r"voor"), (r"\bknead", r"kneed"), (r"\bgrease[ds]?\b", r"vet"), (r"\bline (?:a|the|two|2|an)\b", r"bekleed|beleg"),
    (r"\bseason", r"smaak|kruid"), (r"\bgarnish", r"garneer|garnering|versier"), (r"\bminced\b", r"gehakt|fijn|geperst"),
    (r"\bdiced\b", r"blokjes"), (r"\bsear\b", r"schroei|bruin|aanbraad|braad"), (r"\bbroil", r"grill"), (r"\bsift", r"zeef|gezeefd"),
    (r"\bstir", r"roer|meng"), (r"\bbeat\b", r"klop|mix|meng"), (r"\bdrain", r"giet|uitlek|afgegoten"), (r"\bchop", r"hak|gehakt|snij|snipper"),
    (r"\bbake\b", r"bak"), (r"\bboil", r"kook|kokend"), (r"\bmelt", r"smelt|gesmolten"), (r"\bslice", r"snij|plak|gesneden"),
]]


def term_score(bron, vertaling):
    """Hoeveel keukentermen uit de bronzin zijn goed terug te vinden in de vertaling?"""
    return sum(1 for e, n in _TERM_NL if e.search(bron) and n.search(vertaling))


def kies(bron, kandidaten):
    """Beste vertaling van een zin: meeste goede termen, minste Engels; bij gelijkspel de eerste (vloeiendste)."""
    return max(kandidaten, key=lambda v: (term_score(bron, v) * 2 - engels_over(v), -kandidaten.index(v)))


def engels_over(tekst):
    """Hoeveel duidelijk Engelse woorden staan er nog in een Nederlandse vertaling?"""
    return sum(1 for w in re.findall(r"[a-zA-Z][a-zA-Z'-]*", tekst) if w.lower() in _ENGELS)


_VERPAK = re.compile(r"^((?:cans?|tins?|jars?|packages?|pkgs?\.?|packets?|bags?|box(?:es)?|bottles?|bunch(?:es)?|heads?|sprigs?"
                     r"|slices?|pieces?|cartons?|blocks?|loaf|loaves|ears?|stalks?|ribs?|fillets?|containers?|tubs?|sheets?)\s+)(?!of\b)", re.I)


def verpakking(tekst, bron):
    """'can black beans' -> 'can of black beans': anders leest het model 'can' als werkwoord."""
    if bron != "en":
        return tekst
    return _VERPAK.sub(lambda m: m.group(1) + "of ", tekst, count=1)


_NL_CORR = [(re.compile(p, re.I) if not re.search(r"\[[A-Z][a-z]\]", p) else re.compile(p), g) for p, g in NL_CORRECTIES]
