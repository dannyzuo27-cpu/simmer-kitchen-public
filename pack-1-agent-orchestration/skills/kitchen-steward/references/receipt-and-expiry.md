# Global Supermarket Receipt Decoder & Country Shelf-Life Reference

## 1. Common Receipt Abbreviation Decoder (OCR Assist)
- **US / Canada (Walmart, Trader Joe's, Kroger, Costco)**:
  - `ORG BBY SPN` → Organic Baby Spinach (`spinach`, fridge, 3d)
  - `BNLS SKNLS CHKN THGH / BRST` → Boneless Skinless Chicken Thigh / Breast (`chicken`, fridge, 2d)
  - `GRD BF 85/15` → Ground Beef (`beef`, fridge, 2d)
  - `X-LRG PSTR EGGS` → Pasture-Raised Eggs (`eggs`, US fridge 21d)
  - `SLKN TOFU` / `EX FRM TOFU` → Silken / Extra Firm Tofu (`tofu`, fridge, 5d)
  - `BROC CRWNS` → Broccoli Crowns (`broccoli`, fridge, 5d)
  - `FRZ PLD SHMP` → Frozen Peeled Shrimp (`shrimp`, freezer, 90d)
- **UK / EU (Tesco, Sainsbury's, Aldi, Lidl, Carrefour)**:
  - `FREE RANGE EGGS 12PK` → Eggs (`eggs`, pantry/fridge 14–21d)
  - `CHKN THIGH FILLETS` → Chicken Thighs (`chicken`, fridge, 2d)
  - `UHT SEMI SKIM MILK` → UHT Milk (`milk`, unopened pantry 90d; opened fridge 4d)
- **China / East Asia (盒马, 美团买菜, 叮咚, 山姆, 业务超市)**:
  - `冰鲜去骨鸡腿排` → Chicken Thigh (`chicken`, fridge, 2d)
  - `内酯豆腐 / 绢豆腐` → Silken Tofu (`tofu`, fridge, 3d)
  - `有机嫩菠菜 / 菠菜苗` → Baby Spinach (`spinach`, fridge, 2–3d)
  - `东北干花菇 / 干香菇` → Dried Shiitake (`mushroom`, pantry, 180d)
  - `全麦意面 / 豚骨拉面` → Pasta / Instant Ramen (`pasta` / `ramen`, pantry, 180–240d)

## 2. Country-Aware Default Shelf-Life Rules
| Category | Zone | Default `days_left` | Regional Food Safety Nuance |
| :--- | :--- | :---: | :--- |
| Leafy Greens (Spinach, Lettuce, Bok Choy) | `fridge` | `3` | High-priority expiry rescue |
| Cruciferous / Root Veg (Broccoli, Carrots, Tomatoes) | `fridge` | `5–7` | Tomatoes better cool pantry if unripe |
| Raw Poultry / Fish / Ground Meat | `fridge` | `2` | Always prompt user: *"Reply 'freeze' if put in freezer (90d)"* |
| Frozen Meat / Shrimp / Dumplings | `freezer` | `90` | Moving freezer → fridge resets `days_left = 2` |
| Silken / Fresh Tofu | `fridge` | `3–5` | Check package date if visible on OCR |
| Fresh Pasteurized Milk | `fridge` | `5–7` | UHT unopened defaults to `pantry`, `90d` |
| Eggs | `fridge` (US/JP/KR) / `fridge` or `pantry` (EU/CN) | `14–21` | Washed eggs (US/JP) MUST stay in `fridge` |
| Dry Pantry (Pasta, Ramen, Dried Mushrooms, Rice) | `pantry` | `180` | Auto-routed on restock when matching dry/instant keywords |

## 3. Private Receipt Price Tracking Rule
- Whenever a receipt or order screenshot shows an item price (e.g., `$4.99`, `¥15.80`, `£2.40`), record numeric `unit_price` in `fridge_items.unit_price`.
- When an expiring item (`days_left <= 2`) is consumed in `/api/cook/finish`, increment `household_profile.zero_waste_streak_days` and add `unit_price` (or mild country default if null, clearly marked `≈`) to `household_profile.total_saved_amount`.
