"""Commerce (CDC Butin, lot 4) : paquet 1.7.0, actions `trade_offer`, `haggle`, `trade_payment` et `merchant_stock`."""
import asyncio
import json

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.trade_package import build_trade_package
from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_resolution import PACKAGE_1_7_0, PACKAGE_1_11_0, creature, request, resolve
from .test_spells import SRD


def load(name):
    return json.loads((SRD / name).read_text(encoding="utf-8"))


def trade(action, *creatures, rolls=None):
    return request(action, *(creatures or [creature("pc-1")]), rolls=rolls, phase="out_of_combat")


def bricks(data, brick):
    return [effect for effect in data.get("effects", []) if effect["brick"] == brick]


def test_package_1_7_0_is_reproducible_and_sealed():
    published = load("resolution_versions/1.7.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.7.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_7_0
    assert {k: v for k, v in published.items() if k != "sha256"} == build_trade_package(load("resolution_versions/1.6.0.json"))
    base = load("resolution_versions/1.6.0.json")
    assert published["recipes"] == base["recipes"] and published["carrying"] == base["carrying"]
    assert {"trade_offer", "haggle", "trade_payment", "merchant_stock"} <= set(package["actions"])
    assert package["trade"]["coins"]["gp"] == 100 and package["trade"]["resale"]["equipment"] == [1, 2]


def test_offer_buys_at_srd_cost_and_buys_back_at_half(client):
    """BU-15, BU-18 : une épée longue coûte 15 po ; le marchand la rachète la moitié (SRD « Selling Equipment »)."""
    data = resolve(client, trade({"kind": "trade_offer", "item": "equipment/longsword", "side": "buy"}))["data"]
    assert data["outcome"] == "effects" and data["catalog"] == {"version": "1.11.0", "sha256": PACKAGE_1_11_0}
    assert bricks(data, "outcome.trade_offer") == [{"brick": "outcome.trade_offer", "item": "equipment/longsword",
        "side": "buy", "unit_cp": 1500, "price_cp": 1500, "rules": ["rule:coin_values"]}]
    sell = resolve(client, trade({"kind": "trade_offer", "item": "equipment/longsword", "side": "sell"}), lang="fr")["data"]
    [offer] = bricks(sell, "outcome.trade_offer")
    assert offer["price_cp"] == 750 and offer["rules"] == ["rule:selling_equipment"]
    # Objet préparé hors SRD, au prix du MJ : moitié à la revente, prix entier pour une marchandise ou un objet de valeur.
    custom = resolve(client, trade({"kind": "trade_offer", "price_cp": 501, "side": "sell"}))["data"]
    assert bricks(custom, "outcome.trade_offer")[0]["price_cp"] == 250
    coins = resolve(client, trade({"kind": "trade_offer", "price": {"gp": 4, "sp": 1}, "side": "sell"}))["data"]
    assert bricks(coins, "outcome.trade_offer")[0] | {} == {"brick": "outcome.trade_offer", "side": "sell",
        "unit_cp": 410, "price_cp": 205, "rules": ["rule:selling_equipment"]}
    gem = resolve(client, trade({"kind": "trade_offer", "price_cp": 5000, "side": "sell", "facts": {"valuable": True}}))["data"]
    assert bricks(gem, "outcome.trade_offer")[0]["price_cp"] == 5000


def test_magic_item_value_by_rarity_and_gm_referral_when_unpriced(client):
    """Valeur selon la rareté, moitié pour une potion ; rareté variable ou artefact : le MJ fixe le prix."""
    potion = resolve(client, trade({"kind": "trade_offer", "item": "magic_item/potion-of-climbing", "side": "buy"}))["data"]
    [offer] = bricks(potion, "outcome.trade_offer")
    assert offer["unit_cp"] == 5000 and offer["rules"] == ["rule:magic_item_values"]
    scroll = resolve(client, trade({"kind": "trade_offer", "item": "magic_item/spell-scroll", "side": "buy"}))["data"]
    assert scroll["outcome"] == "gm_referral" and scroll["referral"]["reason"] == "price_not_set"
    resolve(client, trade({"kind": "trade_offer", "item": "equipment/no-such-thing", "side": "buy"}), status=422)
    resolve(client, trade({"kind": "trade_offer", "side": "buy"}), status=422)


def test_haggle_lowers_a_purchase_price_on_success_with_the_gm_dc(client):
    """BU-17 : test de Charisme (Persuasion) contre le DD du marchand ; réussite → prix d'achat -10 %."""
    referred = resolve(client, trade({"kind": "haggle", "skill": "persuasion", "side": "buy", "price_cp": 1500,
                                      "rollers": ["pc-1"]}))["data"]
    assert referred["outcome"] == "gm_referral" and referred["referral"]["suggested_dc"] == 15
    body = {"kind": "haggle", "skill": "persuasion", "side": "buy", "price_cp": 1500, "dc": 15, "rollers": ["pc-1"]}
    first = resolve(client, trade(body, creature("pc-1", skill_proficiencies=["persuasion"])))["data"]
    [roll] = first["rolls"]
    assert first["outcome"] == "roll_required" and roll["skill"] == "persuasion" and roll["ability"] == "cha"
    assert roll["modifier"] == 3 + 2  # Cha 16, maîtrise de Persuasion
    won = resolve(client, trade(body, creature("pc-1", skill_proficiencies=["persuasion"]),
                                rolls=[{"id": "ability_check:pc-1", "dice": [11]}]))["data"]
    [haggle] = bricks(won, "outcome.haggle")
    assert haggle["success"] is True and haggle["price_cp"] == 1500 and haggle["new_price_cp"] == 1350
    assert won["notes"][0]["code"] == "rule_not_validated" and won["notes"][0]["rules"][0]["ref"] == "rule:haggle"
    lost = resolve(client, trade(body, rolls=[{"id": "ability_check:pc-1", "dice": [5]}]))["data"]
    assert bricks(lost, "outcome.haggle")[0]["new_price_cp"] == 1500
    sold = resolve(client, trade({**body, "side": "sell", "price_cp": 750, "skill": "intimidation"},
                                 rolls=[{"id": "ability_check:pc-1", "dice": [20]}]))["data"]
    assert bricks(sold, "outcome.haggle")[0]["new_price_cp"] == 825
    resolve(client, trade({**body, "skill": "athletics"}), status=422)


def test_payment_spends_small_coins_first_and_gives_change(client):
    data = resolve(client, trade({"kind": "trade_payment", "price_cp": 1500, "purse": {"gp": 10, "sp": 60}}))["data"]
    [payment] = bricks(data, "outcome.trade_payment")
    assert payment["affordable"] is True and payment["pay"] == {"sp": 60, "gp": 9} and payment["change"] == {}
    change = resolve(client, trade({"kind": "trade_payment", "price_cp": 250, "purse": {"gp": 5}}))["data"]
    assert bricks(change, "outcome.trade_payment")[0] | {} == {"brick": "outcome.trade_payment", "price_cp": 250,
        "affordable": True, "pay": {"gp": 3}, "change": {"sp": 5}, "rules": ["rule:coin_values"]}
    poor = resolve(client, trade({"kind": "trade_payment", "price_cp": 250, "purse": {"sp": 2, "xx": 9}}))["data"]
    assert bricks(poor, "outcome.trade_payment")[0]["affordable"] is False
    # Vente : le marchand paie le prix, en po, pa et pc ; la bourse n'est pas nécessaire.
    sale = resolve(client, trade({"kind": "trade_payment", "price_cp": 755, "side": "sell"}))["data"]
    [paid] = bricks(sale, "outcome.trade_payment")
    assert paid["affordable"] is True and paid["pay"] == {} and paid["change"] == {"gp": 7, "sp": 5, "cp": 5}


def test_merchant_stock_is_reproducible_from_a_seed_and_follows_the_settlement(client):
    """BU-15 : stock généré à partir des règles et du lieu ; même graine, même étal."""
    body = {"kind": "merchant_stock", "merchant": "blacksmith", "settlement": "town", "seed": 42}
    first = bricks(resolve(client, trade(body))["data"], "outcome.merchant_stock")[0]
    again = bricks(resolve(client, trade(body))["data"], "outcome.merchant_stock")[0]
    assert first == again and len(first["items"]) == 10 and first["rules"] == ["rule:merchant_stock"]
    assert all(item["item"].startswith("equipment/") and item["unit_cp"] > 0 and 1 <= item["quantity"] <= 5
               for item in first["items"])
    other = bricks(resolve(client, trade({**body, "seed": 7}))["data"], "outcome.merchant_stock")[0]
    assert other["items"] != first["items"]
    village = bricks(resolve(client, trade({**body, "merchant": "alchemist", "settlement": "village"}))["data"],
                     "outcome.merchant_stock")[0]
    assert village["items"] == []
    city = bricks(resolve(client, trade({**body, "merchant": "alchemist", "settlement": "city"}))["data"],
                  "outcome.merchant_stock")[0]
    assert city["items"] and all(item["item"].startswith("magic_item/") and item["quantity"] == 1
                                 for item in city["items"])
    resolve(client, trade({**body, "merchant": "tavern"}), status=422)


def test_older_packages_do_not_know_trade_and_mcp_answers_like_rest(client):
    pinned = resolve(client, {**trade({"kind": "trade_offer", "item": "equipment/longsword", "side": "buy"}),
                              "catalog_version": "1.6.0"})["data"]
    assert pinned["outcome"] == "gm_referral" and pinned["referral"]["reason"] == "unsupported_action"
    body = trade({"kind": "trade_offer", "item": "equipment/longsword", "side": "sell"})
    rest = resolve(client, body)

    async def run():
        result = await client.app.state.mcp.call_tool("resolve_action", {"request": body, "edition": EDITION, "lang": "en"})
        assert not result.is_error
        return result.structured_content
    assert asyncio.run(run()) == rest
