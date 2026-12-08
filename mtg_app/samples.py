"""Sample Commander decks for offline demos (short curated lists)."""

from __future__ import annotations

SAMPLES: dict[str, str] = {
    "Atraxa counters midrange": """
Commander
1 Atraxa, Praetors' Voice

Deck
1 Sol Ring
1 Arcane Signet
1 Fellwar Stone
1 Command Tower
1 Exotic Orchard
1 Breeding Pool
1 Hallowed Fountain
1 Godless Shrine
1 Overgrown Tomb
1 Watery Grave
1 Temple Garden
1 Forest
1 Island
1 Plains
1 Swamp
1 Cultivate
1 Farseek
1 Kodama's Reach
1 Nature's Lore
1 Three Visits
1 Counterspell
1 Swan Song
1 Negate
1 Swords to Plowshares
1 Path to Exile
1 Anguished Unmaking
1 Assassin's Trophy
1 Cyclonic Rift
1 Toxic Deluge
1 Supreme Verdict
1 Farewell
1 Rhystic Study
1 Smothering Tithe
1 Esper Sentinel
1 Deepglow Skate
1 Doubling Season
1 Inexorable Tide
1 Flux Channeler
1 Evolution Sage
1 Karn's Bastion
1 Tekuthal, Inquiry Dominus
1 Ezuri, Stalker of Spheres
1 Oath of Teferi
1 Teferi, Master of Time
1 Vraska, Betrayal's Sting
1 Ajani, Sleeper Agent
1 Dig Through Time
1 Fact or Fiction
1 Painful Truths
1 Demonic Tutor
1 Vampiric Tutor
1 Enlightened Tutor
1 Worldly Tutor
1 Fierce Guardianship
1 Teferi's Protection
1 Heroic Intervention
1 Beast Within
1 Generous Gift
1 Chaos Warp
""".strip(),
    "Krenko goblin aggro": """
Commander
1 Krenko, Mob Boss

Deck
1 Sol Ring
1 Arcane Signet
1 Ruby Medallion
1 Heraldic Banner
1 Skullclamp
1 Ashnod's Altar
1 Phyrexian Altar
1 Impact Tremors
1 Purphoros, God of the Forge
1 Goblin Chieftain
1 Goblin Warchief
1 Goblin Recruiter
1 Muxus, Goblin Grandee
1 Krenko, Tin Street Kingpin
1 Legion Warboss
1 Goblin Matron
1 Goblin Sharpshooter
1 Skirk Prospector
1 Warren Instigator
1 Hobgoblin Bandit Lord
1 Torbran, Thane of Red Fell
1 Chaos Warp
1 Vandalblast
1 Blasphemous Act
1 Faithless Looting
1 Thrill of Possibility
1 Jeska's Will
1 Mana Geyser
1 Dockside Extortionist
1 Treasure Cruise
1 Mountain
1 Castle Embereth
1 Spinerock Knoll
1 Nykthos, Shrine to Nyx
1 Myriad Landscape
1 Forgotten Cave
1 Goblin Bombardment
1 Shared Animosity
1 Coat of Arms
1 Vanquisher's Banner
1 Lightning Greaves
1 Swiftfoot Boots
1 Deflecting Swat
1 Tibalt's Trickery
1 Outpost Siege
""".strip(),
    "Millicent spirit control": """
Commander
1 Millicent, Restless Revenant

Deck
1 Sol Ring
1 Arcane Signet
1 Azorius Signet
1 Talisman of Progress
1 Command Tower
1 Glacial Fortress
1 Hallowed Fountain
1 Prairie Stream
1 Skycloud Expanse
1 Port Town
1 Plains
1 Island
1 Path to Exile
1 Swords to Plowshares
1 Dovin's Veto
1 Counterspell
1 Negate
1 Supreme Verdict
1 Wrath of God
1 Farewell
1 Ghostly Prison
1 Propaganda
1 Sphere of Safety
1 Rhystic Study
1 Smothering Tithe
1 Supreme Phantom
1 Rattlechains
1 Spectral Sailor
1 Shacklegeist
1 Remorseful Cleric
1 Drogskol Captain
1 Hanged Executioner
1 Patron of the Moon
1 Moonsilver Key
1 Otawara, Soaring City
1 Eiganjo, Seat of the Empire
1 Teferi's Protection
1 Everybody Lives!
1 Austere Command
1 Time Wipe
1 Fact or Fiction
1 Brainstorm
1 Ponder
1 Preordain
1 Opt
1 Mentor of the Meek
1 Intangible Virtue
1 Anointed Procession
""".strip(),
    "Meren recursion value": """
Commander
1 Meren of Clan Nel Toth

Deck
1 Sol Ring
1 Arcane Signet
1 Golgari Signet
1 Talisman of Resilience
1 Command Tower
1 Overgrown Tomb
1 Woodland Cemetery
1 Tainted Wood
1 Forest
1 Swamp
1 Sakura-Tribe Elder
1 Wood Elves
1 Farhaven Elf
1 Eternal Witness
1 Reclamation Sage
1 Caustic Caterpillar
1 Viscera Seer
1 Yahenni, Undying Partisan
1 Dictate of Erebos
1 Grave Pact
1 Butcher of Malakir
1 Sheoldred, Whispering One
1 Mikaeus, the Unhallowed
1 Gray Merchant of Asphodel
1 Mindslicer
1 Ravenous Chupacabra
1 Fleshbag Marauder
1 Merciless Executioner
1 Plaguecrafter
1 Spore Frog
1 Assassin's Trophy
1 Beast Within
1 Abrupt Decay
1 Toxic Deluge
1 Damnation
1 Living Death
1 Birthing Pod
1 Jarad's Orders
1 Buried Alive
1 Victimize
1 Animate Dead
1 Reanimate
1 Phyrexian Reclamation
1 Journey to Eternity
1 Midgar, City of Mako
1 Bojuka Bog
1 Reliquary Tower
1 Heroic Intervention
""".strip(),
}


def sample_names() -> list[str]:
    return list(SAMPLES.keys())


def sample_text(name: str) -> str:
    return SAMPLES[name]
