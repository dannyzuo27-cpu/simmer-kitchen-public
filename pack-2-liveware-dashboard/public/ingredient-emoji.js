/* Shared browser/Node matching rules; data lives in schema/ingredient-emojis.json. */
(function (root) {
  function createIngredientEmojiResolver(rules) {
    const aliasesByLength = rules.flatMap(({emoji, aliases}) => aliases.map(alias => ({emoji, alias})))
      .sort((a, b) => [...b.alias].length - [...a.alias].length);
    return function ingredientEmoji(name, stored, fallback = '🥬') {
      if (stored && stored !== '🥬' && stored !== '🛒') return stored;
      if (typeof name === 'string') { try { name = JSON.parse(name); } catch {} }
      const texts = (name && typeof name === 'object' ? [name.zh, name.en] : [name])
        .filter(Boolean).map(t => String(t).normalize('NFKC').toLowerCase());
      for (const {emoji, alias} of aliasesByLength) {
        const matched = /^[\x00-\x7F]+$/.test(alias)
          ? texts.some(t => new RegExp('(?<![a-z])' + alias.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replaceAll(' ', '[\\s_-]*') + 's?(?![a-z])').test(t))
          : texts.some(t => t.replace(/\s+/g, '').includes(alias));
        if (matched) return emoji;
      }
      return stored || fallback;
    };
  }
  function createRecipeEmojiResolver(ingredientRules, recipeRules) {
    const ingredient = createIngredientEmojiResolver(ingredientRules);
    const dish = createIngredientEmojiResolver(recipeRules.rules);
    return function recipeEmoji(title, category = 'main', stored) {
      if (stored && stored !== '🍲') return stored;
      return dish(title, null, '') || ingredient(title, null, '') || recipeRules.categories[category] || '🍲';
    };
  }
  if (typeof module === 'object' && module.exports) module.exports = {createIngredientEmojiResolver, createRecipeEmojiResolver};
  else {
    root.ingredientEmoji = createIngredientEmojiResolver(root.ingredientEmojiRules);
    root.recipeEmoji = createRecipeEmojiResolver(root.ingredientEmojiRules, root.recipeEmojiRules);
  }
})(globalThis);
