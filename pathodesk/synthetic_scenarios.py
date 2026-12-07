"""Original fictional reporting examples for development fixtures."""

from dataclasses import dataclass


ORGANIZATIONS = (
    "Dunder Mifflin Medical Center", "Pawnee General Hospital", "Gotham University Hospital",
    "Springfield Medical Center", "Stardew Valley Clinic",
)
PHYSICIANS = (
    "Gregory House", "James Wilson", "Lisa Cuddy", "Meredith Grey", "Cristina Yang",
    "Perry Cox", "John Dorian", "Stephen Strange", "Allison Cameron", "Eric Foreman",
    "Robert Chase", "Miranda Bailey", "Richard Webber", "Elliot Reid", "Christopher Turk",
)
PATHOLOGISTS = ("Dana Scully", "Beverly Crusher", "Leonard McCoy", "Martha Jones", "Maura Isles")

# Demographics below belong to invented patients. They do not describe the characters' biographies.
PATIENT_NAMES = """
Michael|Scott
Leslie|Knope
Pam|Beesly
Jim|Halpert
Dwight|Schrute
Ron|Swanson
Chandler|Bing
Monica|Geller
Ross|Geller
Rachel|Green
Hermione|Granger
Harry|Potter
Walter|White
Jesse|Pinkman
Saul|Goodman
Tony|Stark
Peter|Parker
Bruce|Wayne
Diana|Prince
Geralt|of Rivia
Lara|Croft
Arthur|Morgan
Wednesday|Addams
Morticia|Addams
Homer|Simpson
Marge|Simpson
Lisa|Simpson
Bart|Simpson
Maggie|Simpson
Luke|Skywalker
Leia|Organa
Han|Solo
Anakin|Skywalker
Obi-Wan|Kenobi
Padmé|Amidala
Poe|Dameron
Finn|Mertens
Marceline|Abadeer
Simon|Petrikov
BMO|Beemo
Frodo|Baggins
Bilbo|Baggins
Samwise|Gamgee
Meriadoc|Brandybuck
Peregrin|Took
Éowyn|of Rohan
Arwen|Undómiel
Elizabeth|Bennet
Fitzwilliam|Darcy
Jane|Bennet
Emma|Woodhouse
Jo|March
Amy|March
Meg|March
Beth|March
Anne|Shirley
Gilbert|Blythe
Nancy|Drew
Sherlock|Holmes
John|Watson
Irene|Adler
Hercule|Poirot
Miss|Marple
Tintin|Reporter
Clark|Kent
Lois|Lane
Selina|Kyle
Barry|Allen
Hal|Jordan
Wanda|Maximoff
Natasha|Romanoff
Steve|Rogers
Carol|Danvers
Miles|Morales
Kamala|Khan
Matt|Murdock
Jessica|Jones
Luke|Cage
Ororo|Munroe
Jean|Grey
Scott|Summers
Charles|Xavier
Rogue|D'Ancanto
Remy|LeBeau
Kitty|Pryde
Link|of Hyrule
Zelda|of Hyrule
Samus|Aran
Cloud|Strife
Tifa|Lockhart
Aerith|Gainsborough
Jill|Valentine
Leon S.|Kennedy
Chris|Redfield
Claire|Redfield
Ellie|Williams
Joel|Miller
Faith|Connors
Peter|Parker
Hermione|Grainger
""".strip().splitlines()


@dataclass(frozen=True)
class Scenario:
    key: str
    specimen: str
    indication: str
    gross: str
    microscopy: str
    diagnosis: str
    ihc: str = ""
    stains: str = ""
    catalog: str = ""
    molecular: str = ""


SCENARIOS = {
    "GI": (
        Scenario("gastric-gastritis", "Gastric antrum biopsy", "Dyspepsia with antral erythema.",
                 "Two tan mucosal fragments measuring 2 and 3 mm.", "Antral mucosa shows a mild lamina propria lymphoplasmacytic infiltrate without neutrophilic activity or intestinal metaplasia.",
                 "Mild chronic inactive gastritis.", catalog="Gastric antrum biopsy"),
        Scenario("colonic-adenoma", "Colorectal polyp", "Polyp removed at surveillance colonoscopy.",
                 "A sessile tan mucosal polyp measuring 5 mm.", "Crowded tubular glands show elongated, stratified nuclei. No high-grade dysplasia is seen.",
                 "Tubular adenoma with low-grade dysplasia."),
        Scenario("colonic-surveillance", "Colonic biopsy", "Surveillance sampling for longstanding colitis.",
                 "Two pale mucosal fragments measuring 2–3 mm.", "Crypt architecture is mildly distorted. No cryptitis, crypt abscesses or dysplasia are identified.",
                 "Quiescent chronic colitis."),
        Scenario("barrett", "Distal oesophageal biopsy", "Endoscopic surveillance of a short segment of Barrett oesophagus.",
                 "Three pale mucosal fragments measuring 1–3 mm.", "Columnar mucosa contains goblet cells. No epithelial dysplasia is identified.",
                 "Intestinal metaplasia without dysplasia."),
    ),
    "Skin": (
        Scenario("nevus", "Skin excision", "Pigmented papule, excision for histology.",
                 "Skin ellipse 12 × 6 mm with a central 4 mm brown papule.", "Symmetrical dermal melanocytic nests mature with depth. No atypical mitoses are seen.", "Intradermal melanocytic naevus."),
        Scenario("bcc", "Skin excision", "Slowly enlarging pearly papule.",
                 "Skin ellipse 16 × 8 mm with a 5 mm central papule.", "Dermal nests of basaloid cells show peripheral palisading and focal stromal clefting.", "Nodular basal cell carcinoma."),
        Scenario("keratosis", "Skin shave", "Raised scaly lesion.",
                 "A tan skin shave 7 mm across.", "Acanthosis, papillomatosis and horn cysts are present.", "Seborrhoeic keratosis."),
    ),
    "Breast": (
        Scenario("breast-core", "Breast core biopsy", "Core biopsy of a screen-detected mass.",
                 "Three pale cores measuring 8–12 mm.", "Angulated malignant glands infiltrate desmoplastic stroma.", "Invasive breast carcinoma of no special type.",
                 "Pancytokeratin highlights the infiltrating epithelial cells."),
        Scenario("breast-excision", "Breast wide local excision", "Excision of the mass sampled in the prior core biopsy.",
                 "Breast tissue 46 × 35 × 20 mm with an 11 mm firm stellate focus.", "Angulated malignant glands infiltrate fibrous stroma adjacent to biopsy site change.", "Residual invasive breast carcinoma of no special type."),
        Scenario("fibroadenoma", "Breast core biopsy", "Circumscribed breast mass sampled under imaging guidance.",
                 "Three pale cores measuring 5–11 mm.", "Bland ducts are compressed by a low-cellularity fibrous stroma.", "Fibroadenoma."),
    ),
    "Gynaecological": (
        Scenario("endometrial-polyp", "Endometrial polypectomy", "Polyp removed for abnormal uterine bleeding.",
                 "Tan polypoid fragments measuring 13 mm in aggregate.", "Irregular endometrial glands lie in fibrous stroma with thick-walled vessels. No cytological atypia is seen.", "Benign endometrial polyp."),
        Scenario("leiomyoma", "Uterine myomectomy", "Symptomatic uterine mass.",
                 "A firm, well-circumscribed 48 mm nodule with a whorled cut surface.", "Interlacing fascicles of bland smooth muscle lack tumour cell necrosis and significant atypia.", "Leiomyoma."),
        Scenario("cervix", "Cervical punch biopsy", "Cervical lesion sampled at colposcopy.",
                 "A 3 mm tan fragment.", "Mature squamous epithelium overlies stroma with a chronic inflammatory infiltrate. No dysplasia is identified.", "Chronic cervicitis."),
    ),
    "Urological": (
        Scenario("prostate", "Prostate needle cores", "Targeted sampling for a raised PSA.",
                 "Three slender pale cores measuring 8–14 mm.", "Benign glands show variable luminal dilatation with patchy stromal chronic inflammation.", "Benign prostatic tissue with patchy chronic inflammation."),
        Scenario("bladder", "Bladder transurethral resection", "Papillary bladder lesion at cystoscopy.",
                 "Multiple soft papillary fragments, 12 mm in aggregate.", "Delicate fibrovascular cores are lined by mildly atypical, relatively orderly urothelium. No stromal invasion is identified in the sections.", "Low-grade papillary urothelial carcinoma, non-invasive in the tissue examined."),
        Scenario("kidney", "Renal mass partial nephrectomy", "Small enhancing cortical renal mass.",
                 "A partial nephrectomy with a 24 mm yellow cortical mass.", "Nests of clear cells are separated by a delicate branching vascular network.", "Clear cell renal cell carcinoma.",
                 "The tumour cells express PAX8 and show diffuse membranous CAIX staining."),
    ),
    "Hepatopancreatobiliary": (
        Scenario("gallbladder", "Cholecystectomy", "Recurrent biliary colic.",
                 "Gallbladder 76 × 30 mm with a 3 mm wall and two faceted calculi.", "The wall shows fibrosis and a patchy lymphoplasmacytic infiltrate.", "Chronic cholecystitis with cholelithiasis."),
        Scenario("liver", "Liver needle biopsy", "Persistent aminotransferase elevation.",
                 "A tan core 16 mm long.", "Macrovesicular steatosis involves approximately 30% of hepatocytes. No definite hepatocyte ballooning is seen.", "Hepatic steatosis.",
                 stains="Perls stain shows no stainable iron in hepatocytes."),
    ),
    "Respiratory": (
        Scenario("lung-granuloma", "Transbronchial lung biopsy", "Pulmonary nodules under investigation.",
                 "Three soft tan fragments measuring 1–3 mm.", "Compact non-necrotising granulomas are present in alveolated lung.", "Non-necrotising granulomatous inflammation.",
                 stains="Ziehl–Neelsen and Grocott stains show no organisms in the sections examined."),
        Scenario("lung-carcinoma", "Lung core biopsy", "Peripheral pulmonary mass on imaging.",
                 "Two pale cores measuring 7 and 9 mm.", "Malignant epithelial cells form infiltrative acini.", "Pulmonary adenocarcinoma.",
                 "Tumour cells express TTF-1 and Napsin A.", molecular="EGFR exon 19 deletion detected in the fictional targeted assay."),
    ),
    "Other": (
        Scenario("placenta", "Placenta", "Prenatally collected placental material in a synthetic chronology exception.",
                 "Three soft red-brown fragments, 18 mm in aggregate.", "Chorionic villi and decidua are present, without acute inflammation in the examined sections.", "Placental tissue."),
        Scenario("lipoma", "Subcutaneous mass excision", "Mobile subcutaneous nodule.",
                 "A 32 mm lobulated yellow nodule with a thin fibrous capsule.", "Mature adipocytes form uniform lobules separated by delicate fibrous septa.", "Lipoma."),
        Scenario("node", "Lymph node excision", "Persistent localised lymphadenopathy.",
                 "An ovoid 18 mm lymph node with a homogeneous tan cut surface.", "Architecture is preserved with polarised reactive follicles and patent sinuses.", "Reactive follicular hyperplasia."),
    ),
}
