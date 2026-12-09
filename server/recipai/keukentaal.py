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
    "spelt flour": "speltmeel", "cornstarch": "maizena", "corn starch": "maizena", "cornflour": "maizena",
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
    "greek yogurt": "Griekse yoghurt", "plain yogurt": "naturel yoghurt", "evaporated milk": "koffiemelk",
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
    "pumpkin seeds": "pompoenpitten",
    # vlees en vis
    "chicken breast": "kipfilet", "chicken breasts": "kipfilets", "boneless skinless chicken breasts": "kipfilets zonder vel",
    "chicken thighs": "kippendijen", "boneless skinless chicken thighs": "kippendijfilet", "chicken": "kip",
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
}

# Bekende fouten van het vertaalmodel (na vertaling, Nederlands)
NL_CORRECTIES = [
    (r"\bbloem voor alle doeleinden\b", "bloem"), (r"\bmeel voor alle doeleinden\b", "bloem"),
    (r"\balzijdige bloem\b", "bloem"), (r"\buniversele bloem\b", "bloem"),
    (r"\bkoosjer zout\b", "grof zout"), (r"\bkosher zout\b", "grof zout"), (r"\bperkamentpapier\b", "bakpapier"),
    (r"\bperkament papier\b", "bakpapier"), (r"\bbakvel\b", "bakplaat"), (r"\bbakblad\b", "bakplaat"),
    (r"\bbak ?plaat\b", "bakplaat"), (r"\bbak ?soda\b", "zuiveringszout"), (r"\bbakken frisdrank\b", "zuiveringszout"),
    (r"\bbakpoeder soda\b", "zuiveringszout"), (r"\bmaïszetmeel\b", "maizena"), (r"\bmaiszetmeel\b", "maizena"),
    (r"\bzware room\b", "slagroom"), (r"\bzware slagroom\b", "slagroom"), (r"\bkookspray\b", "bakspray"),
    (r"\bfrituurpan\b(?=.*\bmet\b)", "koekenpan"), (r"\bkoriander bladeren\b", "korianderblaadjes"),
    (r"\bgroene uien\b", "lente-uitjes"), (r"\bsjalotjes\b", "sjalotten"), (r"\bkruidnagels? (?:van )?knoflook\b", "teentjes knoflook"),
    (r"\bknoflookkruidnagels?\b", "teentjes knoflook"), (r"\bbel ?peper\b", "paprika"), (r"\bpaprika peper\b", "paprika"),
    (r"\bcourgettes\b", "courgettes"), (r"\bvoorverwarm(?:en)? de oven\b", "verwarm de oven voor"),
    (r"\bhalf-en-half\b", "koffieroom"), (r"\bboterbloem\b", "boter en bloem"),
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
LIJSTEN = {("en", "nl"): EN_NL, ("de", "nl"): DE_NL}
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


# ----------------------------------------------------------------------------- maten beschermen

# Maten in de bereiding blijven precies zoals ze zijn (anders wordt "8 oz" bijvoorbeeld "8 ons", en dat is iets anders).
_GETAL = r"(?:\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?|\d+\s*/\s*\d+|\d+\s+\d+/\d+|[½¼¾⅓⅔⅛]|\d+[½¼¾⅓⅔⅛])"
_EENHEID = (r"(?:cups?|tablespoons?|tbsps?|tbs|teaspoons?|tsps?|ounces?|oz|pounds?|lbs?|fl\.? ?oz|pints?|quarts?|gallons?|sticks?"
            r"|grams?|g|kg|kilograms?|ml|milliliters?|millilitres?|l|liters?|litres?|cl|dl|inch(?:es)?|cm|mm"
            r"|°\s?[CF]|º\s?[CF]|degrees?(?:\s+[CF](?:ahrenheit|elsius)?)?)")
_MAAT = re.compile(rf"(?<![\w/]){_GETAL}\s*-?\s*{_EENHEID}(?![a-zA-Z])", re.I)


def voorbewerk(zin, bron, doel):
    """Maten vervangen door een getal-code die het model ongemoeid laat. Geeft (tekst, info) terug."""
    beschermd = []

    def vervang(m):
        beschermd.append(m.group(0))
        return f"{len(beschermd) * 1111}"  # 1111, 2222, ... : gewone getallen, die blijven staan

    if os.environ.get("RECIPAI_VERTALER_BESCHERM", "1") == "1":
        tekst = _MAAT.sub(vervang, zin)
    else:
        tekst = zin
    # Vaste termen alvast in de doeltaal zetten (het model neemt ze over)
    lijst = LIJSTEN.get((bron, doel))
    if lijst and bron == "en":
        for en, nl in _VOOR_VERVANG:
            tekst = en.sub(nl, tekst)
    return tekst, beschermd


def nabewerk(vertaling, beschermd, origineel, bron, doel):
    uit = vertaling
    for i, maat in enumerate(beschermd, start=1):
        code = f"{i * 1111}"
        if code in uit:
            uit = uit.replace(code, maat, 1)
        else:
            # Het model heeft de code veranderd (bijv. "1.111"): probeer die vormen, anders achteraan niets doen
            alt = re.compile(rf"{code[0]}[.,\s]?{code[1:]}")
            if alt.search(uit):
                uit = alt.sub(maat, uit, count=1)
    if doel == "nl":
        for patroon, goed in _NL_CORR:
            uit = patroon.sub(goed, uit)
    uit = re.sub(r"\s+([,.;:!?])", r"\1", uit)
    uit = re.sub(r"\s{2,}", " ", uit).strip()
    # Model ontspoord (veel te lang, herhalingen)? Dan liever het origineel dan onzin.
    if len(uit) > 4 * len(origineel) + 40 or re.search(r"(\b\w+\b)(?:\W+\1\b){4,}", uit):
        return origineel
    return _hoofdletter(origineel, uit)


# Termen die we vóór het model al vervangen (alleen meerwoordige of vaak fout vertaalde termen)
_VOOR_LIJST = [
    "all-purpose flour", "all purpose flour", "baking soda", "bicarbonate of soda", "kosher salt", "parchment paper",
    "baking sheet", "sheet pan", "heavy cream", "heavy whipping cream", "half-and-half", "confectioners' sugar",
    "confectioners sugar", "powdered sugar", "cornstarch", "corn starch", "green onions", "scallions", "cilantro",
    "zucchini", "eggplant", "bell pepper", "red pepper flakes", "cooking spray", "dutch oven", "skillet", "broiler",
]
_VOOR_VERVANG = [(re.compile(rf"\b{re.escape(t)}\b", re.I), EN_NL[t]) for t in _VOOR_LIJST]
_NL_CORR = [(re.compile(p, re.I), g) for p, g in NL_CORRECTIES]
