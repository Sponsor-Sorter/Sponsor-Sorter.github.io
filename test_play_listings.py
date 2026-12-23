import unittest
from unittest.mock import patch
from play_listings import ARMIES, HOLLOW, GAMES, added, validate, matches, released

URL = 'https://play.google.com/store/apps/details?id=' + ARMIES
PAGE = ('<link rel="canonical" href="' + URL + '&amp;hl=en"><button><span>Install</span></button>'
        '<script type="application/ld+json">{"@type":"SoftwareApplication","name":"Armies at War",'
        '"url":"' + URL + '","operatingSystem":"ANDROID","author":{"name":"Fairplay Gaming"},'
        '"offers":[{"availability":"https://schema.org/InStock"}]}</script>')


class Listings(unittest.TestCase):
    def test_accept_installable(self):
        self.assertTrue(matches(PAGE, ARMIES, GAMES[ARMIES]))
        self.assertTrue(matches(PAGE.replace(ARMIES, HOLLOW).replace('Armies at War', 'Hollow Crown'),
                                HOLLOW, GAMES[HOLLOW]))

    def test_reject_unavailable_or_wrong_product(self):
        for fake in (PAGE.replace('Install', 'Pre-register'), PAGE.replace('<button>', '<button disabled>'),
                     PAGE.replace('Fairplay Gaming', 'Somebody'), PAGE.replace('InStock', 'PreOrder'),
                     PAGE.replace(ARMIES, HOLLOW, 1), PAGE.replace(ARMIES, HOLLOW),
                     PAGE.replace('play.google.com','fake.example'), PAGE.replace('Armies at War','Different'),
                     PAGE.replace('ANDROID','IOS'), '<h1>Install</h1>', ''):
            self.assertFalse(matches(fake, ARMIES, GAMES[ARMIES]))

    def test_independent_and_monotonic(self):
        for one, other in ((ARMIES,HOLLOW), (HOLLOW,ARMIES)):
            self.assertEqual(added(set(), lambda k,t: k == one), [one])
            self.assertEqual(added({one}, lambda k,t: True), [other])
            self.assertEqual(added({one}, lambda k,t: False), [])
        self.assertEqual(added(set(GAMES), lambda *a: self.fail('already verified')), [])

    def test_reject_unknown_packages(self):
        for s in (None, {}, {'version':1,'available':['unknown']}, {'version':1,'available':[HOLLOW,HOLLOW]}):
            with self.assertRaises(ValueError):
                validate(s)

    def test_timeout_stays_pending(self):
        with patch('play_listings.urlopen', side_effect=TimeoutError()):
            self.assertFalse(released(ARMIES, GAMES[ARMIES]))
