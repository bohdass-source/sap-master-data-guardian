"""Given names that differ by a letter or two but belong to different people.

Members of one household share surname and address. "Martin" and "Martina" or "Tim" and "Tom" are
then two persons and not a typing error, although the strings are very similar. Two different
names from this list never match. Spelling variants of one name (Stephan/Stefan) are unified by
`spelling_key` before the comparison.
"""

_NAMES = """
achim adam adrian albert alexander alexandra alfred alina amelie andre andrea andreas angela angelika
anika anja anke anna anne annemarie annette annika anton antonia antje arne arno astrid axel barbara bastian
beate ben benjamin benno bernd bernhard bettina bianca birgit birte bjoern britta bruno carina carl carla
carlo carmen carola carolin caroline carsten cecilia charlotte christa christian christiane christina
christine christoph claas clara claudia claudius clemens corinna cornelia cornelius dagmar daniel daniela
david dennis dieter dirk dominik doris dorothea eberhard eckhard edgar edith elena elfriede elias elisa
elisabeth elke ella elsa emil emilia emily emma erhard eric erich erik erika erna ernst erwin eugen eva
fabian felix ferdinand finn florian frank franz franziska frauke frederik frida friederike friedrich
fritz gabi gabriel gabriele gerald gerd gerda gerhard gerlinde gertrud gisela gottfried gregor greta grete
guenter gudrun guido gustav hanna hannelore hannes hans harald harry hartmut hedwig heide heidemarie heidi
heike heiko heiner heinrich heinz helena helene helga helge helmut henning henrik henry herbert hermann
hilde hildegard holger horst hubert hugo ida ilse ina ines inga inge ingeborg ingo ingrid irene iris
irina irma isabel isabell isabella jakob jan jana janina janine jannik jannis jennifer jens jessica joachim
jochen johann johanna johannes jonas jonathan joerg josef josefine juergen jule julia julian juliane julius
jutta kai karen karin karl karla karlheinz karolin karoline karsten katharina katja katrin kerstin kevin
kirsten klara klaus konrad konstantin kristin kristina kurt lara larissa lars laura laurin lea lena leni
lennard lennart leo leon leona leonard leonie levin liam lian lias lieselotte lilli lina linda linus lisa
lore lorenz lothar louis louisa louise luca lucas lucia ludwig luis luisa luise luka lukas lutz lydia
magdalena maik maike maja malte manfred manuel manuela marc marcel marco marcus maren margarete margit
margot margret maria marianne marie mario marion marius marita mark marko markus marlene marlies marta
martha martin martina marvin mathilde matthias max maximilian mechthild meike melanie merle mia micha
michael michaela mika mike mila milan milena mirco mirja mirjam mirko monika moritz nadine nadja natalie
nele niclas nico nicolas nicole niels nikita niklas niko nikolas nils nina noah nora norbert olaf ole
oliver olivia oskar oswald otto patricia patrick paul paula pauline peter petra philipp pia rainer ralf
raphael rebecca regina regine reiner reinhard reinhold renate rene ria richard rita robert robin roland
rolf roman ronja rosa rosemarie rudi rudolf ruediger ruth sabine sabrina samuel sandra sara sarah sascha
sebastian siegfried sigrid silja silke silvia simon simone sina sofia sofie sonja sophia sophie stefan
stefanie steffen steffi stella sten susanne sven svenja sybille sylvia tanja tatjana theo theodor theresa
thomas thorben thorsten till tim timo tina tobias tom toni torben torsten udo ulf uli ulla ulrich ulrike
ursula ute uwe valentin valentina vanessa vera verena veronika victor victoria viktor viktoria viola
volker volkmar waldemar walter waltraud wendelin werner wilfried wilhelm wilhelmine willi wolfgang yvonne
"""


def spelling_key(name: str) -> str:
    """Unify spellings that are pronounced the same; expects normalised text."""
    key = name.replace("ch", "#")  # keep "ch" while every other "c" becomes "k"
    for written, spoken in (("ph", "f"), ("th", "t"), ("dt", "t"), ("ck", "k"), ("c", "k"), ("y", "i")):
        key = key.replace(written, spoken)
    return key.replace("#", "ch")


_KNOWN = frozenset(spelling_key(name) for name in _NAMES.split())


def are_different_names(a: str, b: str) -> bool:
    """True for two well-known, different names and for unknown names that differ only at the end."""
    key_a, key_b = spelling_key(a), spelling_key(b)
    if key_a == key_b:
        return False
    if key_a in _KNOWN and key_b in _KNOWN:
        return True
    if key_a in _KNOWN or key_b in _KNOWN:
        return False  # one of them is probably a misspelling of the other
    prefix = next((i for i, (x, y) in enumerate(zip(key_a, key_b, strict=False)) if x != y), None)
    prefix = min(len(key_a), len(key_b)) if prefix is None else prefix
    return prefix >= 3 and max(len(key_a), len(key_b)) - prefix <= 2
