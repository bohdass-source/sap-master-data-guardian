"""Vocabulary of the synthetic generator. Every person, company and place is invented.

The place names do not exist, their postal codes start with "00" (never assigned in Germany),
and mail domains end in the reserved `.example`. The surnames are deliberately dissimilar, so that the
clean data set contains no accidental duplicate candidates.
"""

# place -> postal code
CITIES: dict[str, str] = {
    "Nordlichtstadt": "00101",
    "Sanddornkoog": "00123",
    "Möwenhörn": "00147",
    "Bernsteinfurth": "00211",
    "Quellmoorhausen": "00236",
    "Wolkenbüttel": "00258",
    "Flunderhafen": "00304",
    "Kiefernquell": "00339",
    "Lichterbrück": "00362",
    "Sturmhövel": "00415",
    "Grünfinkental": "00447",
    "Nebelwarder": "00490",
}

STREETS: tuple[str, ...] = (
    "Ahornweg", "Amselstraße", "Bachstelzengasse", "Birkenallee", "Brombeerhang", "Buchenstraße",
    "Deichstraße", "Distelpfad", "Drosselring", "Eichenplatz", "Erlengrund", "Fasanenstraße",
    "Fliederweg", "Fischerstraße", "Gartenstraße", "Ginsterbogen", "Glockenstieg", "Hafenstraße",
    "Haselnussweg", "Heckenrosenstraße", "Holunderallee", "Igelwinkel", "Jasminstraße", "Kapitänsweg",
    "Kastanienallee", "Kranichufer", "Kupferstraße", "Lerchenfeld", "Leuchtturmstraße", "Lindenstraße",
    "Marderstieg", "Mühlenstraße", "Nelkenplatz", "Ostseeblick", "Pappelstraße", "Quittengarten",
    "Rapsblütenweg", "Rosenstraße", "Salzwiesen", "Schäfergasse", "Schlehenring", "Seglerstraße",
    "Tannenhöhe", "Torfstecherweg", "Uferpromenade", "Veilchenstraße", "Wacholderstraße", "Weidenkamp",
    "Ziegeleistraße", "Zwetschgenhof",
)  # fmt: skip

FIRST_NAMES: tuple[str, ...] = (
    "Anja", "Arne", "Bärbel", "Björn", "Carla", "Clemens", "Dörte", "Detlef", "Elke", "Enno",
    "Femke", "Frauke", "Gesa", "Günther", "Hauke", "Hedwig", "Ilka", "Ingo", "Jasper", "Jördis",
    "Karsten", "Kerstin", "Lennart", "Lieselotte", "Malte", "Mechthild", "Nils", "Nurcan", "Okko",
    "Olga", "Philipp", "Petra", "Quirin", "Ragnhild", "Rüdiger", "Silke", "Sönke", "Tjark", "Traute",
    "Ulrike", "Uwe", "Volker", "Wiebke", "Wolfgang", "Xaver", "Yasemin", "Zeynep", "Zoran",
)  # fmt: skip

SURNAMES: tuple[str, ...] = (
    "Achterberg", "Ahlgrimm", "Bäcker", "Bindewald", "Birnstiel", "Böttcher", "Brüggemann", "Buntrock",
    "Carstensen", "Claußen", "Cordua", "Dähnhardt", "Dietzel", "Dombrowski", "Dühring", "Ebbinghaus",
    "Eggebrecht", "Erdmann", "Faßbender", "Fehlhaber", "Fröhlich", "Fuchs", "Gärtner", "Gieseking",
    "Goldammer", "Großkopf", "Grünewald", "Gutknecht", "Haberkorn", "Hänsel", "Hinrichsen", "Höppner",
    "Hufnagel", "Iversen", "Jablonski", "Jürgensen", "Kaltwasser", "Kästner", "Kirschbaum", "Klüver",
    "Knobloch", "Köhler", "Krüger", "Kuhlmann", "Lämmerhirt", "Langhammer", "Liebknecht", "Löwenstein",
    "Lüdtke", "Machnik", "Mehlhorn", "Mißfeldt", "Mönkemeier", "Müller", "Nachtigall", "Niemöller",
    "Nüßlein", "Oellerich", "Osterloh", "Özdemir", "Pfefferkorn", "Pöschel", "Puttkamer", "Quandt",
    "Quasthoff", "Rademacher", "Reißmann", "Rönnfeldt", "Rübsam", "Sauerbier", "Schäfer", "Schlüter",
    "Schönfeld", "Siebenschläfer", "Sonnabend", "Stöver", "Süßmilch", "Tiedemann", "Töpfer",
    "Trautwein", "Türk", "Uhlenbrock", "Unverzagt", "Vahrenkamp", "Vößing", "Wagenknecht", "Weißenborn",
    "Wiedenroth", "Wöhrmann", "Würfel", "Yıldız", "Zabel", "Zeißig", "Zitzewitz", "Zuckschwerdt",
)  # fmt: skip

# (invented company name, legal form)
ORGANIZATIONS: tuple[tuple[str, str], ...] = tuple(
    (name, form)
    for form, names in {
        "GmbH": (
            "Bäckerei Krustenzauber", "Tischlerei Hobelglück", "Autohaus Kolbenfresser",
            "Gärtnerei Blattgold", "Brauerei Schaumkrone", "Zimmerei Dachstuhl Nord",
            "Metallbau Funkenflug", "Druckerei Tintenfisch",
            "Kfz-Werkstatt Ölwechsel", "Spedition Rollende Kiste", "Reinigung Saubermann & Söhne",
            "Glaserei Durchblick", "Hotel Zur Goldenen Möwe", "Kühlhaus Eiszapfen",
            "Fahrradladen Speichenbruch",
            "Molkerei Weiße Wolke", "Textilpflege Bügelfalte", "Maschinenbau Zahnrad Süd",
            "Softwarehaus Nullpunkt", "Catering Löffelweise", "Baustoffe Ziegelrot",
            "Fischräucherei Aalglatt",
            "Gebäudetechnik Schraubstock", "Sägewerk Astloch", "Papierfabrik Eselsohr",
        ),
        "AG": (
            "Wohnbau Dachziegel", "Immobilien Schlüsselbund", "Logistikzentrum Palettenberg",
            "Pharma Tropfenweise", "Versicherung Regenschirm", "Medizintechnik Pulsschlag",
            "Lagerhaus Hochregal", "Werft Kielwasser", "Chemiewerk Reagenzglas", "Kaufhaus Drehtür",
        ),
        "e.K.": (
            "Buchhandlung Lesezeichen", "Blumen Immergrün", "Friseursalon Scherenschnitt",
            "Eisdiele Pistazie",
            "Uhrmacher Zeigersprung", "Schuhmacherei Absatzhoch", "Musikalien Notenschlüssel",
            "Optiker Scharfblick", "Teeladen Samowar", "Goldschmiede Feingehalt", "Spielwaren Kreiselwelt",
            "Antiquitäten Staubfänger",
        ),
        "GmbH & Co. KG": (
            "Windpark Flügelschlag", "Kieswerk Rundkorn", "Biogas Gärtank", "Ferienpark Strandkorb",
            "Getränkemarkt Flaschenpost", "Landhandel Futterrübe", "Möbelhaus Nussbaum & Eiche",
            "Kartbahn Vollgas", "Großbäckerei Teigling", "Campingplatz Zeltstange", "Solarpark Mittagssonne",
        ),
        "e.V.": (
            "Turnverein Klimmzug", "Kleingartenverein Harkenfreunde", "Schützenverein Zwölfer Ring",
            "Ruderclub Steuerbord", "Musikverein Paukenschlag", "Tierheim Samtpfote",
            "Angelfreunde Petri Heil", "Schachclub Bauernopfer", "Heimatverein Spinnrad",
        ),
        "eG": (
            "Wohnungsgenossenschaft Treppenhaus", "Winzer Traubenlese", "Molkereigenossenschaft Rahmtopf",
            "Bürgerenergie Rückenwind", "Einkaufsgemeinschaft Tante Emma", "Agrarvertrieb Ackerfurche",
        ),
    }.items()
    for name in names
)  # fmt: skip

FLOORS: tuple[str, ...] = ("EG", "1. OG", "2. OG", "3. OG", "DG", "UG")
PREMISE_NOTES: tuple[str, ...] = ("links", "rechts", "Mitte", "Hinterhaus", "Ladenlokal", "Anbau")
DEVICE_LOCATION_NOTES: tuple[str, ...] = (
    "Kellerraum Nord", "Hausanschlussraum", "Treppenhaus EG", "Zählerschrank Flur", "Technikraum UG",
)  # fmt: skip

# division -> ((device type, registers), ...), all invented
DEVICE_TYPES: dict[str, tuple[tuple[str, int], ...]] = {
    "STROM": (("DEMO-MME-1", 1), ("DEMO-MME-2T", 2), ("DEMO-IMSYS-3", 3)),
    "GAS": (("DEMO-BALG-G4", 1), ("DEMO-BALG-G6", 1)),
}
MANUFACTURERS: tuple[str, ...] = (
    "Fiktiva Messtechnik",
    "Demozähler Werke",
    "Musterstrom Instruments",
)
INSTALLATION_TYPES: dict[str, tuple[str, ...]] = {"STROM": ("SLP-HH", "SLP-GEW"), "GAS": ("SLP-GAS",)}
