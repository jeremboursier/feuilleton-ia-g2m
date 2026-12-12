from feuilleton.scoring.metrics import norm_word, syllables, words


def test_words_french():
    assert words("l'arbre") == ["l", "arbre"]
    assert words("Ma grand-mère arrive !") == ["ma", "grand-mère", "arrive"]
    assert words("Miaou !") == ["miaou"]
    assert words("Tom, tu as la torche ?") == ["tom", "tu", "as", "la", "torche"]


def test_norm_and_syllables():
    assert norm_word("chats") == norm_word("chat")
    assert norm_word("souris") == "souris"
    assert syllables("chat") == 1
    assert syllables("colimaçon") >= 3
    assert syllables("porte") == 1
