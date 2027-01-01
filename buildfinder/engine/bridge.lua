-- Bridge between the build finder and Path of Building (PoB).
-- Loaded once per process after PoB has started without a window.
--
-- bf_extract()        game data as JSON
-- bf_measure(text)    one build (a Lua table as text) -> measured facts as JSON
-- bf_save(text)       the same build as PoB save file (XML)
-- bf_measure_xml(xml) facts of a foreign build under our settings
-- bf_read_xml(xml)    what a foreign build consists of, for buildfinder/importer.py

local calcs = build.calcsTab.calcs

-- PoB keeps one life back for Runic Ward while it takes damage away. With "25% of Life
-- Loss from Hits is prevented" and a hit of several damage types it hands that one life
-- out again after a deadly hit, and the dead character survived up to ten times as long.
local reducePools = calcs.reducePoolsByDamage
calcs.reducePoolsByDamage = function(...)
	local pools = reducePools(...)
	if pools.Life and pools.Life <= 1.01 and (pools.OverkillDamage or 0) > 0 then pools.Life = 0 end
	return pools
end
local d = build.data
local t_insert, m_max, m_min = table.insert, math.max, math.min

-- Hyrri's Draw makes attacks slower, PoB only knows its additional arrows.
d.skillStatMap["support_scattershot_skill_speed_+%_final"] = { modLib.createMod("Speed", "MORE", nil) }

-- The buff of Charged Staff is meant for quarterstaves. PoB gives it to the staves of spellcasters,
-- and those cannot use it.
for _, mods in pairs(d.skills.ChargedStaffPlayer.statSets[1].statMap) do
	for _, mod in ipairs(mods) do
		if mod.flags == ModFlag.Attack + ModFlag.Staff then mod.flags = ModFlag.Attack + ModFlag.Quarterstaff end
	end
end

-- Minion Pact takes 150% of the player's life from one minion for every single use. None survives
-- that against a boss, and PoB is content with a mirage. So it never helps.
for _, pact in ipairs({ "SupportMinionPactPlayer", "SupportMinionPactPlayerTwo" }) do
	d.skills[pact].statSets[1].statMap["support_minion_pact_damage_+%_final"] = {}
end

-- Derange makes a skill cost Energy Shield, too. Nothing here asks whether that comes back, so it is not offered.
d.skillStatMap["base_skill_gain_es_cost_%_of_mana_cost"] = nil

-- JSON -----------------------------------------------------------------------
local escapes = { ['"'] = '\\"', ['\\'] = '\\\\', ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t' }
local function json(value, out)
	local kind = type(value)
	if kind == "table" then
		if value.__list or value[1] ~= nil then
			out[#out + 1] = "["
			for i = 1, #value do
				if i > 1 then out[#out + 1] = "," end
				json(value[i], out)
			end
			out[#out + 1] = "]"
		else
			out[#out + 1] = "{"
			local first = true
			for k, v in pairs(value) do
				if k ~= "__list" then
					if not first then out[#out + 1] = "," end
					first = false
					json(tostring(k), out)
					out[#out + 1] = ":"
					json(v, out)
				end
			end
			out[#out + 1] = "}"
		end
	elseif kind == "string" then
		out[#out + 1] = '"' .. value:gsub('[%c"\\]', function(c) return escapes[c] or string.format("\\u%04x", c:byte()) end) .. '"'
	elseif kind == "number" then
		if value ~= value then out[#out + 1] = "NaN"
		elseif value == math.huge then out[#out + 1] = "Infinity"
		elseif value == -math.huge then out[#out + 1] = "-Infinity"
		else out[#out + 1] = string.format("%.14g", value) end
	else
		out[#out + 1] = tostring(value)
	end
	return out
end
local function toJson(value) return table.concat(json(value, {})) end
local function list(t) t = t or {}; t.__list = true; return t end

-- game data --------------------------------------------------------------------
local function unmodelled(effect)
	-- Stats PoB has no rule for. Negative ones are drawbacks it does not see.
	local names, drawback = list(), nil
	for _, set in ipairs(effect.statSets or {}) do
		local map = set.statMap or {}
		local level = set.levels and (set.levels[1] or set.levels[20]) or {}
		local function look(stat, value)
			if not (map[stat] or effect.statMap and effect.statMap[stat] or d.skillStatMap[stat]) then
				t_insert(names, stat)
				if type(value) == "number" and value < 0 and (stat:match("damage") or stat:match("speed")) then
					drawback = stat
				end
			end
		end
		for i, stat in ipairs(set.stats or {}) do look(stat, level[i]) end
		for _, stat in ipairs(set.constantStats or {}) do look(stat[1], stat[2]) end
	end
	return names, drawback
end

local function recipe(node)
	local names = list()
	for _, name in ipairs(node.recipe or {}) do t_insert(names, name) end
	return names
end

local function nodeFacts(id, node)
	local kind = "normal"
	if node.type == "ClassStart" or node.type == "AscendClassStart" then kind = "start"
	elseif node.type == "Keystone" then kind = "keystone"
	elseif node.type == "Socket" then kind = "socket"
	elseif node.type == "Notable" then kind = "notable"
	elseif node.isAttribute then kind = "attribute" end
	local options, labels = list(), list()
	if node.isMultipleChoiceVariant then
		for _, option in ipairs(node.options) do
			t_insert(options, tostring(option.effectId))
			t_insert(labels, (option.dn or "") .. ": " .. table.concat(option.sd or {}, ", "))
		end
	end
	local parent = 0
	if node.isMultipleChoiceOption then
		for _, other in ipairs(build.spec.nodes[id].linked) do
			if other.isMultipleChoice then parent = other.id end
		end
	end
	-- Of the weapon masteries each set of weapons gets one. There is one set here.
	local mastery = node.isOnlyWeaponSet and node.ascendancyName and node.isFreeAllocate and #node.linkedId == 1
	if mastery then parent = node.linkedId[1] end
	local links, needs, opens = list(), list(), list()
	for _, other in ipairs(node.linkedId) do t_insert(links, other) end
	for _, other in ipairs(node.unlockConstraint and node.unlockConstraint.nodes or {}) do t_insert(needs, other) end
	if node.isAttribute then
		for _, option in ipairs(node.options) do
			for _, by in ipairs(option.unlockedBy or {}) do t_insert(opens, { name = option.dn, by = by }) end
		end
	end
	local stats = list()
	for _, line in ipairs(node.sd or {}) do t_insert(stats, line) end
	-- What lies around it, for jewels that need no path to the passives there: small circles around
	-- keystones, eight rings around sockets (5 to 12 in PoB's list)
	local function around(from, index)
		local found = list()
		for other in pairs(from and from.nodesInRadius and from.nodesInRadius[index] or {}) do t_insert(found, other) end
		table.sort(found)
		return found
	end
	local near, rings, wide = list(), list(), list()
	if kind == "keystone" and not node.ascendancyName then
		near, wide = around(build.spec.tree.keystoneMap[node.dn], 1), around(build.spec.tree.keystoneMap[node.dn], 4)
	elseif kind == "socket" then for ring = 5, 12 do t_insert(rings, around(build.spec.nodes[id], ring)) end end
	return {
		near = near, rings = rings, wide = wide, needs = needs, opens = opens,
		id = id, name = node.dn or node.name or "", kind = kind, links = links, stats = stats,
		ascendancy = node.ascendancyName or "", options = options, labels = labels, parent = parent,
		free = (node.isFreeAllocate or node.isMultipleChoiceOption) and true or false,
		anoint = recipe(node),
		-- passives that only open under conditions the search does not know
		closed = (node.variantRequirement or node.isOnlyWeaponSet and not mastery
			or node.isQuestReward or node.isQuestFlagNode or node.isGrantedPassive or node.sinister
			or node.type == "Mastery" or node.type == "OnlyImage") and true or false,
	}
end

local function treeData()
	local nodes = list()
	for id, node in pairs(build.spec.tree.nodes) do
		if build.spec.nodes[id] and not node.isOnlyImage and not node.isProxy then t_insert(nodes, nodeFacts(id, node)) end
	end
	local classes = list()
	for classId, class in pairs(build.spec.tree.classes) do
		for ascendId, ascend in pairs(class.classes) do
			if ascend.startNodeId then
				t_insert(classes, { class = class.name, ascendancy = ascend.name, start = class.startNodeId,
					ascendStart = ascend.startNodeId })
			end
		end
	end
	return nodes, classes
end

local function onlySummons(gem)
	-- Unearth also hits by itself, its parts are its own. All others have the skills of the minion as parts.
	return gem.grantedEffect.minionList and not gem.grantedEffect.skillTypes[SkillType.Damage]
end

local function minionSkills(monster)
	-- what PoB can calculate of it, in the order in which it counts them
	local ids = {}
	for _, id in ipairs(d.minions[monster].skillList) do if d.skills[id] then t_insert(ids, id) end end
	return ids
end

-- Damage that a support brings along and that is worth a build of its own. The gem it sits on is
-- one of the parts. zones: how many the player keeps up.
local BY_SUPPORT = {
	["Dark Consequences"] = { support = "Doedre's Undoing", effect = "ChaosFrogExplosionPlayer", zones = 2,
		gems = { "Despair", "Elemental Weakness", "Enfeeble", "Temporal Chains", "Vulnerability" } },
}

local function gemData()
	local skills, supports, seen = list(), list(), {}
	local actives = {}
	for id, gem in pairs(d.gems) do
		local effect = gem.grantedEffect
		if not seen[effect.id] then
			seen[effect.id] = true
			local hidden, drawback = unmodelled(effect)
			local tags = list()
			for tag, on in pairs(gem.tags or {}) do if on then t_insert(tags, tag) end end
			table.sort(tags)
			if effect.support then
				t_insert(supports, { name = gem.name, id = id, family = gem.gemFamily or gem.name,
					lineage = effect.isLineage and true or false, level = effect.levels[1] and effect.levels[1].levelRequirement or 0,
					tier = gem.Tier or 0, text = effect.description or "", unmodelled = hidden, drawback = drawback or "",
					hidden = effect.hidden and true or false })
			elseif not effect.hidden and effect.statSets[1] and effect.levels[1] then
				local weapons = list()
				for name, on in pairs(effect.weaponTypes or {}) do if on then t_insert(weapons, name) end end
				local types = {}
				for name, number in pairs(SkillType) do if effect.skillTypes[number] then types[name] = true end end
				local parts = list()
				if onlySummons(gem) then
					for _, id in ipairs(effect.minionList[1] and minionSkills(effect.minionList[1]) or {}) do
						t_insert(parts, d.skills[id].name)
					end
					if not parts[1] then t_insert(parts, "") end		-- depends on the monster
				else
					for _, set in ipairs(effect.statSets) do t_insert(parts, set.label or "") end
				end
				local level = effect.levels[20] or effect.levels[#effect.levels]
				-- An uncut gem has to be at least of the level of the tier to become this skill.
				local lowest = effect.levels[m_max(gem.Tier or 0, 1)] or effect.levels[1]
				local needs = list()
				for i = 1, 20 do t_insert(needs, effect.levels[i] and effect.levels[i].levelRequirement or 0) end
				t_insert(skills, { name = gem.name, id = id, tags = tags, weapons = weapons, types = types, parts = parts,
					level = lowest.levelRequirement or 0, tier = gem.Tier or 0, needs = needs, maxLevel = gem.naturalMaxLevel or 20,
					spirit = level.spiritReservationFlat or 0, text = effect.description or "", kind = gem.gemType or "",
					unmodelled = hidden, fromItem = effect.fromItem and true or false, fromTree = effect.fromTree and true or false,
					minion = effect.minionList and true or false })		-- empty for spectres, the player picks the monster
				actives[gem.name] = gem
			end
		end
	end
	for name, rule in pairs(BY_SUPPORT) do
		local effect, types, parts = d.skills[rule.effect], {}, list()
		for kind, number in pairs(SkillType) do if effect.skillTypes[number] then types[kind] = true end end
		for _, gem in ipairs(rule.gems) do t_insert(parts, gem) end
		local tags = list()
		for _, tag in ipairs({ "area", "chaos", "spell" }) do t_insert(tags, tag) end
		t_insert(skills, { name = name, id = rule.effect, tags = tags, weapons = list(), types = types, parts = parts, level = 0, maxLevel = 20,
			spirit = 0, text = effect.description or "", kind = "", unmodelled = list(),
			fromItem = false, fromTree = false, minion = false, inside = rule.support })
	end
	return skills, supports
end

local function itemData()
	local bases, mods, runes, uniques = list(), {}, list(), list()
	local forged = {}		-- base that somebody makes with Verisium -> what it is made from, the first name if there are several
	for from, crafts in pairs(d.runeforgingCrafts) do
		for _, craft in ipairs(crafts) do
			if not forged[craft.baseTypeId] or from < forged[craft.baseTypeId] then forged[craft.baseTypeId] = from end
		end
	end
	for id, base in pairs(d.itemBases) do
		local tags = list()
		for tag, on in pairs(base.tags or {}) do if on then t_insert(tags, tag) end end
		table.sort(tags)
		t_insert(bases, { id = id, name = base.name, type = base.type, subType = base.subType or "", tags = tags,
			level = base.req and base.req.level or 0, implicit = base.implicit or "", hidden = base.hidden and true or false, forgedFrom = forged[id] or "",
			weapon = base.weapon and { aps = base.weapon.AttackRateBase, crit = base.weapon.CritChanceBase,
				min = base.weapon.PhysicalMin, max = base.weapon.PhysicalMax } or nil })
	end
	for _, pool in ipairs({ "Item", "Jewel" }) do
		for id, mod in pairs(d.itemMods[pool]) do
			if mod.type == "Prefix" or mod.type == "Suffix" then
				local lines, keys, weights, tags = list(), list(), list(), list()
				for _, line in ipairs(mod) do t_insert(lines, line) end
				for _, tag in ipairs(mod.tags or {}) do t_insert(tags, tag) end
				for i, key in ipairs(mod.weightKey or {}) do t_insert(keys, key); t_insert(weights, mod.weightVal[i]) end
				mods[pool .. ":" .. id] = { pool = pool, type = mod.type, group = mod.group, level = mod.level or 1,
					lines = lines, keys = keys, weights = weights, tags = tags }
			end
		end
	end
	for name, rune in pairs(d.itemMods.Runes) do
		for slot, mod in pairs(rune) do
			local lines = list()
			for _, line in ipairs(mod) do t_insert(lines, line) end
			t_insert(runes, { name = name, slot = slot, level = mod.levelReq or 0, limit = mod.limit or 0,
				limitId = mod.limitId or name, body = mod.canSocketInChakraSlots and not mod.isSocketBound or false, kind = mod.type or "", lines = lines })
		end
	end
	for _, item in pairs(main.uniqueDB.list) do
		if item.base then
			local variants, lines, unknown = list(), list(), list()
			for _, name in ipairs(item.variantList or {}) do t_insert(variants, name) end
			for _, group in ipairs({ item.implicitModLines, item.explicitModLines }) do
				for _, line in ipairs(group) do
					if item:CheckModLineVariant(line) then
						t_insert(lines, line.line)
						if line.extra or not line.modList or #line.modList == 0 then t_insert(unknown, line.line) end
					end
				end
			end
			local alts = 0
			for i, key in ipairs({ "hasAltVariant", "hasAltVariant2", "hasAltVariant3", "hasAltVariant4", "hasAltVariant5" }) do
				if item[key] then alts = i end
			end
			local grants = list()
			for _, skill in ipairs(item.grantedSkills or {}) do
				t_insert(grants, d.skills[skill.skillId] and d.skills[skill.skillId].name or skill.skillId)
			end
			t_insert(uniques, { name = item.title, base = item.baseName, type = item.base.type, raw = item.raw,
				level = item.requirements and item.requirements.level or 0, limit = item.limit or 0, variants = variants,
				selected = item.variant or 0, alts = alts, lines = lines, unknown = unknown, grants = grants,
				source = item.source or "", league = item.league or "" })
		end
	end
	return bases, mods, runes, uniques
end

-- Some items and passives grant a skill with the name of an ordinary gem, like
-- Earthbound's Spark. The name always means the ordinary one. A support can also
-- be called like a skill.
local skillByName, supportByName = {}, {}
do
	local ranks = { [skillByName] = {}, [supportByName] = {} }
	for id, gem in pairs(d.gems) do
		local effect = gem.grantedEffect
		local byName = effect.support and supportByName or skillByName
		local rank = (effect.hidden and "1" or "0") .. ((effect.fromItem or effect.fromTree) and "1" or "0") .. id
		local known = ranks[byName][gem.name]
		if not known or rank < known then byName[gem.name], ranks[byName][gem.name] = gem, rank end
	end
end

local function supportFits(skills)
	-- PoB's own rule decides which support may be socketed next to which skill.
	local fits = {}
	for _, skill in ipairs(skills) do
		local rule = BY_SUPPORT[skill.name]
		local gem = skillByName[rule and rule.gems[1] or skill.name]
		local names = list()
		local function fitsTo(support, effect)
			local instance = { level = 20, quality = 0, enabled = true, gemData = gem, skillId = effect.id }
			local active = { activeEffect = { grantedEffect = effect, gemData = gem, srcInstance = instance },
				skillTypes = copyTable(effect.skillTypes), minionSkillTypes = effect.minionSkillTypes }
			active.actor = { enemy = { player = false } }
			active.actor.enemy.player = active.actor
			local ok, fit = pcall(calcLib.canGrantedEffectSupportActiveSkill, support, active)
			return ok and fit
		end
		-- the gem of a totem also has the skill that the totem uses
		local more = rule and { d.skills[rule.effect] } or gem.grantedEffect.skillTypes[SkillType.SummonsTotem] and gem.additionalGrantedEffects or {}
		for id, other in pairs(d.gems) do
			local support = other.grantedEffect
			if support.support and not support.hidden then
				local fit = fitsTo(support, gem.grantedEffect)
				for _, effect in ipairs(more) do fit = fit or not effect.support and fitsTo(support, effect) end
				if fit and not (rule and other.name == rule.support) then t_insert(names, other.name) end
			end
		end
		table.sort(names)
		fits[skill.name] = names
	end
	return fits
end

local function supportConflicts(supports)
	-- One support can give the skill a property (a cooldown, seals) that another
	-- one does not accept. PoB still counts both together.
	for _, support in ipairs(supports) do
		support.conflicts = list()
		local exclude = d.gems[support.id].grantedEffect.excludeSkillTypes
		if exclude and exclude[1] then
			for _, other in ipairs(supports) do
				local added = {}
				for _, kind in ipairs(d.gems[other.id].grantedEffect.addSkillTypes or {}) do added[kind] = true end
				if other ~= support and next(added) and calcLib.doesTypeExpressionMatch(exclude, added) then
					t_insert(support.conflicts, other.name)
				end
			end
			table.sort(support.conflicts)
		end
	end
end

-- What can be a spectre or a companion. Only those that PoB recommends, somebody has
-- looked at them. Of the 600 others many do things a player cannot use.
local function monsterData()
	local monsters = list()
	for id, monster in pairs(d.spectres) do
		local flags, parts = monster.extraFlags or {}, list()
		if flags.recommendedSpectre or flags.recommendedBeast then
			for _, skill in ipairs(minionSkills(id)) do t_insert(parts, d.skills[skill].name) end
			t_insert(monsters, { id = id, name = monster.name, parts = parts, spectre = flags.recommendedSpectre and true or false,
				beast = flags.recommendedBeast and true or false })
		end
	end
	return monsters
end

function bf_extract()
	local nodes, classes = treeData()
	local skills, supports = gemData()
	local bases, mods, runes, uniques = itemData()
	supportConflicts(supports)
	return toJson({ nodes = nodes, classes = classes, skills = skills, supports = supports, bases = bases,
		mods = mods, runes = runes, uniques = uniques, monsters = monsterData(), fits = supportFits(skills), version = launch.versionNumber })
end

-- building ------------------------------------------------------------------------
local specs, itemCache, itemCount, attributeCache = {}, {}, 0, {}
local cachedItems, MOST_ITEMS = 0, 1000		-- a parsed item needs about 40 KB
local specCount, MOST_SPECS = 0, 4				-- a passive tree with its class about 20 MB
local function makeItem(want)
	local cached = itemCache[want.key]
	if cached then return cached end
	local item = new("Item"):Item(want.raw)
	if not item.base then error("unknown item: " .. want.raw:sub(1, 80)) end
	if not want.own and item.quality ~= nil and (item.base.weapon or item.base.armour) then item.quality = 20 end
	if want.anoint then
		t_insert(item.enchantModLines, 1, { line = "Allocates " .. want.anoint, enchant = true, implicit = true, modTags = {}, modList = {} })
	end
	if want.runes and #want.runes > 0 then
		-- an own item can have more sockets than there are runes in it
		item.itemSocketCount = m_max(#want.runes, want.own and item.itemSocketCount or 0)
		item.sockets = {}
		for i = 1, item.itemSocketCount do item.sockets[i] = { color = "S", group = i - 1 } end
		item.runes = want.runes
		item:UpdateRunes()
	end
	item:BuildAndParseRaw()
	itemCount = itemCount + 1
	item.id = itemCount
	item:BuildModList()
	itemCache[want.key] = item
	cachedItems = cachedItems + 1
	build.itemsTab.items[item.id] = item
	return item
end

local function specFor(character, ascendancy)
	local key = character .. "/" .. ascendancy
	local entry = specs[key]
	if entry then return entry end
	if specCount >= MOST_SPECS then specs, specCount = {}, 0 end
	specCount = specCount + 1
	local spec = new("PassiveSpec"):PassiveSpec(build, latestTreeVersion)
	local tree = spec.tree
	for classId, class in pairs(tree.classes) do
		if class.name == character then
			spec:SelectClass(classId)
			for ascendId, ascend in pairs(class.classes) do
				if ascend.name == ascendancy then spec:SelectAscendClass(ascendId) end
			end
		end
	end
	if spec.curAscendClassName ~= ascendancy then error("unknown class " .. key) end
	local base = {}
	for id, node in pairs(spec.allocNodes) do base[id] = node end
	entry = { spec = spec, base = base, choice = {} }
	specs[key] = entry
	return entry
end

local function chosenNode(entry, id, pick)
	-- "+5 to any attribute" passives and passives with several versions
	local key = id .. ":" .. pick
	local node = entry.choice[key]
	if node then return node end
	local spec, treeNode = entry.spec, entry.spec.tree.nodes[id]
	node = copyTableSafe(treeNode, true, true)
	local option
	for _, candidate in ipairs(treeNode.options) do
		if candidate.dn == pick or tostring(candidate.effectId) == pick then option = candidate end
	end
	if not option then error("passive " .. id .. " has no choice " .. pick) end
	spec:ReplaceNode(node, option)
	spec.tree:ProcessStats(node)
	node.alloc, node.allocMode = true, 0
	if treeNode.isMultipleChoiceVariant then node.variantEffectId = option.effectId end		-- or the choice is not saved
	entry.choice[key] = node
	return node
end

-- A timeless jewel changes the passives around it. PoB does that while it looks
-- for all paths through the tree, far too slow for every single measurement.
local attributeNames = { Strength = true, Dexterity = true, Intelligence = true, Attribute = true }
local function conqueredNode(entry, node, conqueror)
	local key = node.id .. ":" .. node.dn .. ":" .. conqueror.type .. conqueror.id
	if entry.choice[key] ~= nil then return entry.choice[key] end
	local spec, other = entry.spec, nil
	local legion = spec.tree.legion.nodes
	if node.type == "Keystone" then
		for _, candidate in ipairs(legion) do
			if candidate.id == conqueror.type .. "_keystone_" .. conqueror.id then other = candidate end
		end
	elseif node.type == "Normal" and conqueror.type == "abyss" then
		other = attributeNames[node.dn] and "tribute" or legion[201]
	end
	local new = false
	if other then
		new = copyTableSafe(node, true, true)
		if other == "tribute" then spec:NodeAdditionOrReplacementFromString(new, " \n+3 to Tribute")
		else spec:ReplaceNode(new, other) end
		spec:ReconnectNodeToClassStart(new)
		new.alloc, new.allocMode = true, 0
	end
	entry.choice[key] = new
	return new
end

-- What jewels do to the tree itself, not to the character.
local function jewelsChangeTree(entry, alloc)
	local spec, conquered = entry.spec, false
	for _, slot in ipairs(build.itemsTab.orderedSlots) do
		local node = slot.nodeId and alloc[slot.nodeId]
		local item = node and build.itemsTab.items[slot.selItemId]
		local data = item and item.jewelData
		if data and data.jewelIncEffectFromClassStart then
			node.connectedToStart = true
			spec:SetNodeDistanceToClassStart(node)
		end
		if data and data.conqueredBy and data.conqueredBy.conqueror and not conquered then
			conquered = true			-- only one historic jewel counts
			for id in pairs(node.nodesInRadius and node.nodesInRadius[item.jewelRadiusIndex] or {}) do
				if alloc[id] and not alloc[id].ascendancyName then
					alloc[id] = conqueredNode(entry, alloc[id], data.conqueredBy.conqueror) or alloc[id]
				end
			end
		end
	end
end

-- Some passives can only be taken with another one, or with one version of it.
-- Without that they do nothing, whatever a build says.
local function isOpen(node, want, taken)
	local other, nodes = node.variantRequirement, build.spec.nodes
	if other and (not taken[other.nodeId] or other.effectId and tostring(other.effectId) ~= want.choices[other.nodeId]) then return false end
	for _, id in ipairs(node.unlockConstraint and node.unlockConstraint.nodes or {}) do
		if not taken[id] or nodes[id] and not isOpen(nodes[id], want, taken) then return false end
	end
	return true
end

-- Few things look at it, so gems need not remember that they are corrupted.
local function corruptionCounts()
	for _, item in pairs(build.itemsTab.items) do
		if (item.raw or ""):match("[Cc]orrupted Gems") then return true end
	end
	for _, node in pairs(build.spec.allocNodes) do
		for _, line in ipairs(node.sd or {}) do if line:match("[Cc]orrupted Gems") then return true end end
	end
	return false
end

local usedSlots, currentGoal = {}, nil

-- PoB's own starting settings, taken from an empty build
local defaults = {}
do
	local set = build.configTab.configSets[build.configTab.activeConfigSetId]
	for name, value in pairs(set.input) do defaults[name] = value end
end

local function setGoal(goal, level, melee)
	local key = goal.enemy .. "/" .. level .. "/" .. tostring(melee)
	if currentGoal == key then return end
	currentGoal = key
	build.characterLevel = level
	build.characterLevelAutoMode = false
	local tab = build.configTab
	local set = tab.configSets[tab.activeConfigSetId]
	local input, placeholder = set.input, set.placeholder
	wipeTable(input)
	for name, value in pairs(defaults) do input[name] = value end
	-- PoB fills in stacks and states that a build may never have. All off.
	for _, name in ipairs({ "demonFormStacks", "multiplierDarkWhisper", "multiplierLeviathanScale", "multiplierSacrificialFlame",
		"multiplierStunnedRecently", "multiplierWarcryUsedRecently", "enemyCriticalWeaknessStacks", "configBossFaceBroken",
		"ScorchStacks", "multiplierWitheredStackCountSelf" }) do placeholder[name] = 0 end
	placeholder.multiplierCurrentEnergyShield = 50
	input.multiplierCurrentEnergyShield = 50
	input.enemyDistance = melee and 20 or 40
	-- Each act takes 10 % of the resistances. After the last one it is the 60 % that PoB takes by itself.
	if level < 65 then
		input.resistancePenalty = 0
		for _, act in ipairs({ 16, 33, 46, 54, 61 }) do if level >= act then input.resistancePenalty = input.resistancePenalty - 10 end end
	end
	input.inDemonForm, input.companionInPresence, input.conditionChampionIntimidate = false, false, false
	input.ConcPathBypassCD, input.FlickerStrikeBypassCD, input.VigilantStrikeBypassCD = false, false, false
	input.touchedDebuffsCount, input.purpleFlameStacks, input.SecondsSinceInevitableCrit = 0, 0, 0
	input.multiplierDarkWhisper, input.multiplierLeviathanScale = 0, 0
	input.enemyCriticalWeaknessStacks = 0
	input.windDancerStacks = 2			-- of 3, they are gone after each hit and come back one a second
	input.DisableEHPGainOnBlock = true
	input.enemyIsBoss = goal.enemy
	input.enemySizePreset = "Medium"
	input.presetBossSkills = "None"
	local boss = goal.enemy ~= "None" and 1 or nil		-- the boss itself is a unique enemy nearby
	input.multiplierNearbyEnemies, input.multiplierNearbyRareOrUniqueEnemies = boss, boss
	tab.input, tab.placeholder = input, placeholder
	tab:BuildModList()
	-- enemy numbers of the boss preset
	tab:BuildModList()
end

local function isMelee(gem)
	return gem and gem.grantedEffect.skillTypes[SkillType.Melee] and true or false
end

-- Items and passives can grant skills. Those that are simply always on count,
-- those somebody would have to cast (like a sigil to stand in) do not.
local grantedCache = {}
local RENEWED = { SigilOfPowerPlayer = true, DemonFormPlayer = true }		-- not always on, but there is a rule for them in PARTIAL
local function isPersistent(skillId)
	local effect = d.skills[skillId]
	if RENEWED[skillId] or BF_TRIGGERED[skillId] or BF_OF_PASSIVES[skillId] then return true end
	local types = effect and effect.skillTypes
	return types and (types[SkillType.Persistent] or types[SkillType.HasReservation]) and not effect.minionList
		and not types[SkillType.Triggered] and not types[SkillType.Meta] and not types[SkillType.Herald]
end

-- Which of the skills that items and passives grant a group is.
local function grantKey(group)
	return (group.gemList[1] and group.gemList[1].skillId or "") .. "@" .. (group.slot or group.source)
end

-- wanted: grant keys that count although nobody has them on all the time
local function grantedGroups(level, wanted)
	local names = {}
	for id, node in pairs(build.spec.allocNodes) do
		-- node.grantedSkills is only filled by a calculation, the modifiers are always there
		for _, skill in ipairs(node.modList and node.modList:List(nil, "ExtraSkill") or {}) do
			if isPersistent(skill.skillId) then t_insert(names, "n" .. id .. skill.skillId) end
		end
	end
	for slot in pairs(usedSlots) do
		local item = build.itemsTab.items[slot.selItemId]
		for _, skill in ipairs(item and item.grantedSkills or {}) do
			if isPersistent(skill.skillId) then t_insert(names, "i" .. item.id .. slot.slotName .. skill.skillId) end
		end
		if item and next(wanted) then t_insert(names, "w" .. item.id .. slot.slotName) end
	end
	for key in pairs(wanted) do t_insert(names, key) end
	if #names == 0 then return {} end
	table.sort(names)
	local key = level .. "|" .. table.concat(names, "|")
	local found = grantedCache[key]
	if not found then
		-- PoB creates these groups itself, but only in its main calculation. That one
		-- also tidies up the tree and the weapons, which is not wanted here.
		found = {}
		wipeGlobalCache()
		build.itemsTab.lastWeaponFlagState = nil
		build.spec.SetGrantedPassiveNodes = function() return false end
		local ok, message = pcall(calcs.initEnv, build, "MAIN")
		build.spec.SetGrantedPassiveNodes = nil
		if not ok then error(message, 0) end
		for _, group in ipairs(build.skillsTab.socketGroupList) do
			local gem = group.gemList[1]
			if group.source and gem and (isPersistent(gem.skillId) and group.source ~= "Default Attack" or wanted[grantKey(group)]) then
				group.displayGemList, group.displaySkillList = nil, nil
				t_insert(found, group)
			end
		end
		wipeTable(build.skillsTab.skillSets[build.skillsTab.activeSkillSetId].removedSocketGroupList)
		grantedCache[key] = found
	end
	return found
end

-- Skills that are held to gather stages, whose time for a stage PoB knows. They are released with as many as they can have:
-- a stage nearly always brings more than it takes, and PoB takes one if nobody says how many. It cuts the number itself.
local ALL_STAGES = 99
local STAGED = { Flameblast = true, Bonestorm = true, Incinerate = true, ["Supercharged Slam"] = true }
local function stagesOf(name) return STAGED[name] and ALL_STAGES or nil end

-- What a player can change on a granted skill: its supports and its settings.
local function customized(group, custom)
	local new, gems = copyTable(group, true), { copyTable(group.gemList[1], true) }
	for _, field in ipairs({ "enabled", "groupCount", "mainActiveSkill" }) do new[field] = custom[field] end
	if not group.slot then new.set1, new.set2, new.set3 = custom.set1, custom.set2, custom.set3 end
	for _, field in ipairs({ "statSet", "skillPart", "skillStageCount", "skillMinion", "skillMinionItemSet", "skillMinionSkill",
		"skillMinionSkillStatSetIndexLookup" }) do gems[1][field] = custom.gemList[1][field] end
	for i = 2, #custom.gemList do gems[i] = custom.gemList[i] end
	new.gemList = gems
	return new
end

local infusedPart, withoutInfusion			-- defined further down

-- A <Skill> element, read by PoB's own loader
local rawNodes = setmetatable({}, { __mode = "v" })
local function rawGroup(text)
	local skills = build.skillsTab
	local node = rawNodes[text]
	if not node then
		local parsed = common.xml.ParseXML(text)
		node = parsed and parsed[1]
		if type(node) ~= "table" or node.elem ~= "Skill" then error("broken gem group: " .. text:sub(1, 80)) end
		rawNodes[text] = node
	end
	local set = { socketGroupList = {}, removedSocketGroupList = {} }
	skills.skillSets.finder = set
	local ok, message = pcall(skills.LoadSkill, skills, node, "finder")
	skills.skillSets.finder = nil
	if not ok then error(message, 0) end
	for _, gem in ipairs(set.socketGroupList[1].gemList) do
		gem.skillStageCount = gem.gemData and stagesOf(gem.gemData.name) or gem.skillStageCount
		withoutInfusion(gem)
	end
	return set.socketGroupList[1]
end

-- The gem that a group is about: supports can come first in the list.
local function leadingGem(group)
	local first
	for _, gem in ipairs(group.gemList) do
		local effect = gem.gemData and gem.gemData.grantedEffect
		if effect and not effect.support then
			if not effect.skillTypes[SkillType.Meta] then return gem end		-- what a gem like Cast on Critical triggers
			first = first or gem
		end
	end
	return first or group.gemList[1]
end
local function leader(group)
	local gem = leadingGem(group)
	return gem and gem.gemData
end

local function effectsOf(gem)
	if not gem.gemData then return { gem.grantedEffect } end
	return { gem.gemData.grantedEffect, unpack(gem.gemData.additionalGrantedEffects or {}) }
end

-- PoB's main calculation notes in every gem what it supports. Later calculations
-- need that for the attributes that supports cost, for Spirit and for some levels.
local function markGems(groups)
	local meta = false
	for _, group in ipairs(groups) do
		for _, gem in ipairs(group.gemList) do
			gem.supportEffect = nil
			gem.displayEffect = gem.displayEffect or { grantedEffect = {} }
			local active
			for _, effect in ipairs(effectsOf(gem)) do
				if effect.support then gem.supportEffect = { grantedEffect = effect, isSupporting = {} } else active = true end
			end
			meta = meta or active and gem.supportEffect and gem.enabled and group.enabled
		end
	end
	if not meta then return end
	-- A gem that is a skill and supports others: only a calculation knows which.
	wipeGlobalCache()
	local env = calcs.initEnv(build, "CALCULATOR")
	for _, skill in ipairs(env.player.activeSkillList) do
		for _, effect in ipairs(skill.effectList) do
			local gem = effect.isSupporting and effect.srcInstance
			if gem and gem.supportEffect then gem.supportEffect = effect end
		end
	end
end

local function bindMonsters(groups)
	-- PoB looks for spectres and tamed beasts in two lists of the whole build and
	-- takes the first one there for a monster that is missing.
	wipeTable(build.spectreList)
	wipeTable(build.beastList)
	for _, group in ipairs(groups) do
		for _, gem in ipairs(group.gemList) do
			local effect = gem.skillMinion and gem.gemData and gem.gemData.grantedEffect
			local known = effect and (effect.name:match("^Spectre") and build.spectreList or effect.name:match("^Companion") and build.beastList)
			if known then
				if not d.minions[gem.skillMinion] then error("unknown monster " .. gem.skillMinion) end
				if not isValueInArray(known, gem.skillMinion) then t_insert(known, gem.skillMinion) end
				-- PoB only takes the Spirit this monster costs if the gem was drawn before,
				-- else 50 for every spectre and nothing for a companion.
				gem.displayEffect = gem.displayEffect or { grantedEffect = {} }
			end
		end
	end
end

local function setGroups(groups)
	local skills = build.skillsTab
	bindMonsters(groups)
	skills.socketGroupList = groups
	skills.skillSets[skills.activeSkillSetId].socketGroupList = groups
	build.mainSocketGroup = 1
end

local lost				-- the granted main skill, if the item for it is gone
local allies = {}		-- minions beside the main skill whose damage counts too: their number in the list of groups
local playerGroup		-- what the player uses while a totem or a gem like Cast on Critical uses the main skill
-- everything: with the granted skills that do not count, for saving
local function apply(want, everything)
	local entry = specFor(want.class, want.ascendancy)
	local spec = entry.spec
	build.spec = spec
	for id, node in pairs(spec.allocNodes) do
		node.alloc, spec.nodes[id].alloc = false, false
	end
	local alloc, notables, smith = {}, 0, 0
	spec.allocNodes = alloc
	for id, node in pairs(entry.base) do node.alloc = true; alloc[id] = node end
	local taken = {}
	for _, id in ipairs(want.nodes) do taken[id] = true end
	for _, id in ipairs(want.nodes) do
		local node = spec.nodes[id]
		if not node then error("unknown passive " .. id) end
		if isOpen(node, want, taken) then
			node.alloc, node.allocMode = true, node.isOnlyWeaponSet and 1 or 0
			if want.choices[id] then node = chosenNode(entry, id, want.choices[id]) end
			alloc[id] = node
			if node.type == "Notable" then
				notables = notables + 1
				if node.applyToArmour then smith = smith + 1 end
			end
		end
	end
	spec.allocatedNotableCount, spec.allocatedSmithBodyArmourNodeCount = notables, smith
	spec.allocatedMasteryCount, spec.allocatedMasteryTypeCount, spec.allocatedMasteryTypes = 0, 0, {}
	wipeTable(spec.jewels)

	local items = build.itemsTab
	items.activeItemSet.weaponSet = 1
	for slot in pairs(usedSlots) do
		if items.runeSlots[slot.slotName] then
			slot:SelByValue("None", "name")
			items.activeItemSet[slot.slotName].runeName = "None"
		else
			slot.selItemId = 0
			if items.activeItemSet[slot.slotName] then items.activeItemSet[slot.slotName].selItemId = 0 end
		end
		usedSlots[slot] = nil
	end
	if cachedItems > MOST_ITEMS then
		itemCache, grantedCache, cachedItems = {}, {}, 0
		wipeTable(items.items)
	end
	for slotName, itemWant in pairs(want.items) do
		local slot, tattoo = items.slots[slotName], items.runeSlots[slotName]
		if tattoo then
			tattoo.slotName = slotName
			tattoo:SelByValue(itemWant.raw, "name")
			items.activeItemSet[slotName].runeName = itemWant.raw
			usedSlots[tattoo] = true
		else
			if not slot then error("no slot " .. slotName) end
			local item = makeItem(itemWant)
			slot.selItemId = item.id
			if items.activeItemSet[slotName] then items.activeItemSet[slotName].selItemId = item.id end
			if slot.nodeId then spec.jewels[slot.nodeId] = item.id end
			usedSlots[slot] = true
		end
	end
	jewelsChangeTree(entry, alloc)

	local function plainGroup(group)
		local gems = {}
		local bySupport = BY_SUPPORT[group.skill]
		local gem = skillByName[bySupport and bySupport.gems[group.part] or group.skill]
		if not gem then error("unknown gem " .. group.skill) end
		local most = gem.naturalMaxLevel or 20
		local corrupted = group.exact and (group.level > most or group.quality > 20)
		t_insert(gems, { gemId = gem.id, nameSpec = gem.name, level = m_min(group.level, most), quality = group.quality,
			enabled = true, enableGlobal1 = true, enableGlobal2 = true, count = group.count or 1, corrupted = corrupted or false,
			corruptLevel = group.exact and m_max(group.level - most, 0) or 0,
			statSet = { [gem.grantedEffectId] = bySupport and 1 or group.part }, statSetCalcs = {}, skillStageCount = stagesOf(gem.name) })
		if onlySummons(gem) then
			gems[1].statSet, gems[1].skillMinionSkill = {}, group.part
			gems[1].skillMinion = group.monster ~= "" and group.monster or nil
		end
		for i = bySupport and 0 or 1, #group.supports do
			local name = i == 0 and bySupport.support or group.supports[i]
			local support = supportByName[name]
			if not support then error("unknown support " .. name) end
			t_insert(gems, { gemId = support.id, nameSpec = support.name, level = 1, quality = 0, enabled = true,
				enableGlobal1 = true, enableGlobal2 = true, count = 1, corrupted = false, corruptLevel = 0, statSet = {}, statSetCalcs = {} })
		end
		local made = { label = "", enabled = true, gemList = gems, mainActiveSkill = 1, mainActiveSkillCalcs = 1 }
		local types = gem.grantedEffect.skillTypes
		if types[SkillType.SummonsTotem] and not types[SkillType.Meta] then
			made.mainActiveSkill, made.mainActiveSkillCalcs = 2, 2		-- what the totem does, not raising it
		end
		if bySupport then made.mainActiveSkill, made.mainActiveSkillCalcs = 2, 2
		elseif group.trigger then
			-- the gem that triggers the skill comes first and is a skill of its own
			local meta = skillByName[group.trigger]
			if not meta then error("unknown gem " .. group.trigger) end
			local most, needs = m_min(20, meta.naturalMaxLevel or 20), meta.grantedEffect.levels
			while most > 1 and needs[most] and (needs[most].levelRequirement or 0) > want.level do most = most - 1 end
			t_insert(gems, 1, { gemId = meta.id, nameSpec = meta.name, level = most, quality = want.level < 85 and group.quality or 20,
				enabled = true, enableGlobal1 = true, enableGlobal2 = true, count = 1, corrupted = false, corruptLevel = 0, statSet = {}, statSetCalcs = {} })
			made.mainActiveSkill, made.mainActiveSkillCalcs = 2, 2
		end
		build.skillsTab:ProcessSocketGroup(made)
		return made
	end

	local groups, customs, wanted, mainKey, helping = {}, {}, {}, nil, {}
	playerGroup = nil
	for i, group in ipairs(want.groups) do
		local made = group.raw and rawGroup(group.raw) or plainGroup(group)
		if group.source then playerGroup = made end
		if made.source then
			local key = grantKey(made)
			customs[key] = made
			if i == 1 then mainKey = key end
			if i == 1 or everything or group.ally then wanted[key] = true end
			if group.ally then helping[key] = true end
		else
			t_insert(groups, made)
			if group.ally then helping[made] = true end
		end
	end
	local main = mainKey and customs[mainKey] or groups[1]
	setGoal(want.goal, want.level, isMelee(leader(main)))
	setGroups({})
	lost = mainKey and leader(main) and leader(main).name or mainKey
	for _, group in ipairs(grantedGroups(want.level, wanted)) do
		local key = grantKey(group)
		if customs[key] then group = customized(group, customs[key]) end
		if key == mainKey then
			t_insert(groups, 1, group)
			lost = nil
		elseif group.enabled or everything then
			t_insert(groups, group)
			if helping[key] then helping[group] = true end
		end
	end
	if lost then t_insert(groups, 1, main) end
	allies = {}
	for i, group in ipairs(groups) do if i > 1 and helping[group] then t_insert(allies, i) end end
	setGroups(groups)
	markGems(groups)
	return entry
end

-- measuring ------------------------------------------------------------------------
-- What the best flask of a level gives back per second while it works. kind: life or mana
local flasks = {}
local function flaskRate(kind, level)
	if not flasks[kind] then
		flasks[kind] = {}
		for id, base in pairs(d.itemBases) do
			if base.type == "Flask" and base.flask and base.flask[kind] and not id:find("Unique") then
				t_insert(flasks[kind], { level = base.req and base.req.level or 0, rate = base.flask[kind] / base.flask.duration })
			end
		end
	end
	local best = 0
	for _, flask in ipairs(flasks[kind]) do if flask.level <= level then best = m_max(best, flask.rate) end end
	return best
end

local damageTypes = { "Physical", "Fire", "Cold", "Lightning", "Chaos" }

-- PoB does not read how many of these there are.
local PACKS = { WolfPackPlayer = "skill_wolf_pack_size", RavenousSwarmPlayer = "ravenous_swarm_maximum_swarm_count" }
local FIRE_SPELLS = 1		-- per second beside commanding minions, estimated

-- Does the character have another skill of this type that somebody uses by hand?
local function usesBeside(...)
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		for _, gem in ipairs(i ~= build.mainSocketGroup and group.enabled and group.gemList or {}) do
			local types = gem.enabled and gem.gemData and gem.gemData.grantedEffect.skillTypes
			local fits = types and types[SkillType.Damage] and not types[SkillType.Persistent]
			for _, kind in ipairs({ ... }) do fits = fits and types[SkillType[kind]] end
			if fits then return true end
		end
	end
	return false
end

-- How many minions of the main skill are really out, or why nobody knows. PoB
-- just multiplies with the number that was typed in.
local function minionCount(env, skill)
	local o, types, effect = env.player.output, skill.skillTypes, skill.activeEffect.grantedEffect
	local limit = tonumber(o.ActiveMinionLimit) or 0
	if types[SkillType.MultipleReservation] then
		local wanted = math.floor(calcs.getActiveSkillCount(skill))
		local free = skill.skillModList:Sum("BASE", skill.skillCfg, "MinionFreeSpiritCount")
		local paid, missing = m_max(wanted - free, 0), -(tonumber(o.SpiritUnreserved) or 0)
		local each = paid > 0 and (skill.skillData.SpiritReservedBase or 0) / paid or 0
		if missing > 0 and each > 0 then wanted = wanted - m_min(math.ceil(missing / each), paid) end
		return m_max(wanted, 0)
	elseif PACKS[effect.id] then
		return calcLib.buildSkillInstanceStats(skill.activeEffect, effect, effect.statSets[1])[PACKS[effect.id]]
	elseif effect.id == "RagingSpiritsPlayer" then
		-- two for every fire spell, somebody has to cast those
		if not usesBeside("Fire", "Spell") then return 0, "no_trigger" end
		return m_min(limit, 2 * FIRE_SPELLS * o.Duration)
	elseif types[SkillType.Triggered] or types[SkillType.OngoingSkill] and types[SkillType.Duration]
			or effect.id == "WardboundMinionsPlayer" then		-- as many as Runic Ward can pay for
		return 0, types[SkillType.TargetsDestructibleCorpses] and "corpse" or "uncounted"
	elseif types[SkillType.HasReservation] then
		return m_max(limit, 1)
	elseif limit > 0 and o.Duration and o.Speed then		-- summoned by hand, for a time
		return m_min(limit, (o.SummonedMinionsPerCast or 1) * o.Speed * o.Duration), types[SkillType.TargetsDestructibleCorpses] and "corpse"
	end
	return 0, "uncounted"
end

-- How often per second hits freeze, electrocute or heavily stun the enemy. Each time makes
-- the next one harder for a while, for a boss six times as hard. The same as PoB does it
-- for the energy of Cast on Elemental Ailment, which starts to measure late on purpose.
local function eventRate(o, kind, hitRate)
	local buildup = tonumber(o[kind .. "BuildupAvg"]) or 0
	if buildup <= 0 or hitRate <= 0 then return 0 end
	local constants = d.gameConstants
	local penalty, lasts = constants[kind .. "ThresholdModifier"] / 100, constants[kind .. "ModifierDuration"]
	local held = constants[kind .. "Duration"] or 4
	held = (held >= 1000 and held / 1000 or held) * (tonumber(o[kind .. "DurationMod"]) or 1)
	local expiries, hit, begin, skipped, measured = {}, 0, 0, 16, 16
	for event = 1, skipped + measured do
		if event == skipped + 1 then begin = hit end
		t_insert(expiries, hit / hitRate + lasts)
		hit = hit + m_max(math.ceil(held * hitRate - 1e-9), 1)
		local total = 0
		while true do
			while expiries[1] and expiries[1] * hitRate <= hit + 1e-9 do table.remove(expiries, 1) end
			local each = buildup / (1 + penalty * #expiries)
			local needed = math.ceil((100 - total) / each - 1e-9)
			local free = expiries[1] and math.ceil(expiries[1] * hitRate - hit - 1e-9) or math.huge
			if needed <= free then
				hit = hit + needed - 1
				break
			end
			total, hit = total + free * each, hit + free
		end
	end
	return measured * hitRate / (hit - begin)
end

local mostHits		-- no more than the charges allow, see chargedFacts
local function hitsPerSecond(o)
	return m_min((tonumber(o.HitChance) or 0) / 100 * (o.HitSpeed or o.Speed or 0) * (o.DpsMultiplier or 1), mostHits or math.huge)
end

local allChargeWays			-- what passives and items say, defined further down
local playerEnv			-- the calculation of what the player uses, see playerGroup
local staff				-- how many charges are in Charged Staff, and the seconds between two uses of it
local MARK_BUFF = 10		-- seconds that the buff of a mark lasts, starts when the mark is activated
-- Banners are placed for a time. For that they need 100 Glory, and every hit on a boss with an attack brings
-- 10: its Power of 20, half of that because it is unique. Only one can stand at a time.
local BANNERS = { ["War Banner"] = "WarBannerPlayer", ["Defiance Banner"] = "DefianceBannerPlayer", ["Dread Banner"] = "DreadBannerPlayer" }
local GLORY_PER_HIT, GLORY_FOR_BANNER = 10, 100
MOST_GLORIOUS = 2			-- an enemy gives Glory twice a second at most, however often it is hit
local PARRY = { every = 4, time = 0.75 }		-- seconds: how often a boss gives the chance for it, estimated, and how long it takes
local BROKEN = 15			-- seconds that fully broken armour stays broken
local brokenArmour = false	-- calculate as if it were
local SIGIL = 11.9			-- seconds that a Sigil of Power lasts
local DEMONFLAME = 1112 / 60		-- life per second that each of up to 10 Demonflames costs
local demon				-- Demon Form: how many of them on average, the share of the time and seconds between two uses
-- Supports that take a part of all life for every use of the skill. felling: for every 5 Rage.
local SACRIFICES = { ["Extraction"] = { life = 0.10 }, ["Sacrificial Offering"] = { life = 0.15 }, ["Guatelitzi's Ablation"] = { life = 0.25 },
	["Medved's Felling"] = { felling = 0.01 }, ["Atziri's Impatience"] = { life = 0.25, mana = 0.25 } }
local supportsIn		-- defined further down
local bonusOf = setmetatable({}, { __mode = "k" })		-- charge rates -> charges for each one that something brings, kept out of the answer
local groupOf = setmetatable({}, { __mode = "k" })		-- entry in "beside" -> its gems, kept out of the answer
local TEMPEST = 5			-- seconds until a player lets a Mana Tempest go and makes a new one, estimated
local SIPHONED = 0.07		-- chance of an infusion from Siphon Elements with quality
local BY_HAND = 4			-- seconds between two uses of a skill that makes a charge, estimated

-- Seconds between two uses of something that a player does beside the main skill to keep its
-- effect up. nil: it is on by itself, or it does nothing here.
local function usedEvery(env, other, freezes, electrocutes)
	local id, types = other.activeEffect.grantedEffect.id, other.skillTypes
	if other.activeEffect.statSet.skillFlags.disable then return end
	if types[SkillType.Mark] then
		local rate = id == "FreezingMarkPlayer" and freezes or id == "VoltaicMarkPlayer" and electrocutes or 0
		return rate > 0 and m_max(1 / rate, MARK_BUFF) or nil
	elseif id == "ChargedStaffPlayer" then return staff and staff.every
	elseif id == "ManaTempestPlayer" then return TEMPEST
	elseif id == "SigilOfPowerPlayer" then return SIGIL
	elseif id == "DemonFormPlayer" then return demon and demon.every
	elseif types[SkillType.Banner] and not types[SkillType.HasReservation] then		-- the banner itself, not the aura
		local o, main = env.player.output, env.player.mainSkill
		local attacks = main.skillTypes[SkillType.Attack] and not main.activeEffect.statSet.skillFlags.totem and hitsPerSecond(o) or 0
		local more = calcLib.mod(other.skillModList, other.skillCfg, "GloryGeneration")
		for _, way in ipairs(allChargeWays(env)) do if way.event == "bannerGlory" then more = more + way.chance end end
		local glory = m_min(attacks, MOST_GLORIOUS) * GLORY_PER_HIT * more
		for _, way in ipairs(allChargeWays(env)) do if way.event == "gloryEverySecond" then glory = glory + way.chance end end
		local lasts = calcSkillDuration(other.skillModList, other.skillCfg, other.skillData, env, env.enemyDB)
		return glory > 0 and m_max(GLORY_FOR_BANNER / glory, lasts) or nil, lasts
	elseif BF_OF_PASSIVES[id] then return BF_OF_PASSIVES[id](env, other, hitsPerSecond(env.player.output), allChargeWays(env))
	elseif types[SkillType.AppliesCurse] and not types[SkillType.Aura] and not types[SkillType.Triggered]
			or id == "SoulOfferingPlayer" or id == "PainOfferingPlayer" then
		local lasts = calcSkillDuration(other.skillModList, other.skillCfg, other.skillData, env, env.enemyDB)
		local zones = 1
		for _, gem in ipairs(other.socketGroup.gemList) do if gem.nameSpec == "Doedre's Undoing" and gem.enabled then zones = 2 end end
		return lasts > 0 and lasts / zones or nil
	end
end

-- Mana and Life Remnants fall down beside the enemy every few seconds, as long as it gets hits, and stay for 8 seconds.
-- Four of them make one walk of 2 seconds, less with more reach. Somebody in close combat stands on them anyway.
local REMNANTS = { ManaRemnantsPlayer = { kind = "mana", every = 2, crits = true }, LifeRemnantsPlayer = { kind = "life", every = 3 } }
local REMNANT_SUPPORTS = {		-- more effect, more of them, more reach
	["Remnant Potency"] = { 0.25, 0, 0 }, ["Remnant Resonance"] = { 0.40, 0, 0 }, ["Remnant Potency III"] = { 0.40, 0, 0 },
	["Magnetic Remnants"] = { 0, 0, 0.35 }, ["Selfless Remnants"] = { -9, 0, 0 },		-- that one gives everything to others
	["Abundant Remnants I"] = { 0, 0.25, 0 }, ["Abundant Remnants II"] = { 0, 0.35, 0 },
	["Harmonic Remnants I"] = { 0, 0, 0.40 }, ["Harmonic Remnants II"] = { 0, 0, 0.60 },
}
local FETCH = 2 / 4
local REARMED = { ["Rearm I"] = 0.25, ["Rearm II"] = 0.35 }		-- chance that a trap goes off once more
local function remnantsOf(env)
	local o, main, found = env.player.output, env.player.mainSkill, {}
	local hits = main.minion and 0 or hitsPerSecond(o)
	if hits <= 0 then return found end
	local hand, clean = o.MainHand or o, 1		-- how long there is no elemental ailment on the enemy
	for _, name in ipairs({ "Ignite", "Shock", "Chill" }) do
		local chance = m_max(tonumber(o[name .. "ChancePerHit"]) or 0, tonumber(o[name .. "Chance"]) or 0, tonumber(o[name .. "ChanceOnHit"] or hand[name .. "ChanceOnHit"]) or 0) / 100
		clean = clean * (1 - m_min(chance * hits * (tonumber(o[name .. "Duration"]) or 0), 1))
	end
	for _, other in ipairs(env.player.activeSkillList) do
		local effect = other.activeEffect
		local rule = REMNANTS[effect.grantedEffect.id]
		if rule and not effect.statSet.skillFlags.disable and not (other.socketGroup and not other.socketGroup.enabled) then
			local often = rule.crits and hits * (tonumber(o.CritChance or hand.CritChance) or 0) / 100 * (1 - clean) or hits
			local level = effect.grantedEffect.statSets[1].levels[effect.level]
			local each = (level and level[1] or 0) + (rule.crits and 2 * (effect.quality or 0) or 0)
			local effects, more, reach, twice = 1, 1, 1, 1
			for _, way in ipairs(allChargeWays(env)) do
				if way.event == "remnantEffect" then effects = effects + way.chance
				elseif way.event == "remnantMore" then more = more + way.chance
				elseif way.event == "remnantReach" then reach = reach + way.chance
				elseif way.event == "remnantTwice" or way.event == "remnantAgain" then twice = twice + way.chance end
			end
			for _, extra in ipairs(supportsIn(other.socketGroup, REMNANT_SUPPORTS)) do effects, more, reach = effects + extra[1], more + extra[2], reach + extra[3] end
			if often > 0 and each > 0 then
				found[rule.kind] = { gives = each * effects * twice, rate = more / (rule.every + 1 / often),
					time = main.skillTypes[SkillType.Melee] and 0 or FETCH / reach }
			end
		end
	end
	return found
end

-- Seconds that the end of a held skill takes, when nothing else can be used. PoB leaves them out.
local function releaseTime(skill)
	local effect = skill.activeEffect
	local set = effect.statSet and (effect.statSet.statSet or effect.statSet) or {}
	for _, stat in ipairs(set.constantStats or {}) do
		if stat[1] == "channel_skill_end_animation_duration_override_ms" then return stat[2] / 1000 end
	end
	return 0
end

local states = {}			-- what PoB wants to be told: modifier -> how much, or true. See statesOf

local function facts(env)
	local o, skill = env.player.output, env.player.mainSkill
	local effect = skill.activeEffect.grantedEffect
	local data = skill.skillData
	local n = function(name) return tonumber(o[name]) or 0 end
	local problems = list()
	local flags = skill.activeEffect.statSet.skillFlags or {}
	if flags.disable or skill.disableReason then t_insert(problems, skill.disableReason or "the skill cannot be used like this") end
	local sources = list()
	-- PoB marks skills as "average damage only" for many reasons. Of an ordinary attack, or a skill that is held and
	-- released, it still knows how often it can be used. Not of an explosion that something else has to cause.
	local function ownPace(set, types, o)
		for _, name in ipairs(set.stats or {}) do if name == "display_statset_hide_usage_stats" then return false end end
		return types[SkillType.Attack] and not types[SkillType.Channel] or (o.HitSpeed or 0) > 0 and not o.Duration
	end
	local onlyAverage = data.showAverage and not ownPace(skill.activeEffect.statSet.statSet or skill.activeEffect.statSet, skill.skillTypes, o) or false
	-- The damage of one actor, the character or one of its minions.
	local function deals(o, data, count, more, used)
		local n = function(name) return tonumber(o[name]) or 0 end
		local function add(name, dps, source)
			if dps and dps > 0 then
				for key, value in pairs(more or {}) do if source[key] == nil then source[key] = value end end
				source.name, source.dps, source.average = name, dps, onlyAverage
				source.reach = BF_REACH(o, used or skill)
				source.uses = o.HitSpeed and not (o.Duration and o.Speed) and o.HitSpeed or o.Speed or 0
				t_insert(sources, source)
			end
		end
		local perHit = n("HitChance") / 100 * (o.HitSpeed or o.Speed or 0) * (o.DpsMultiplier or 1) * count
		local interval = (o.Speed or 0) > 0 and 1 / o.Speed or nil
		local lasting = o.HitSpeed and o.Duration and o.Speed and not data.triggered
		-- What an ascendancy adds to hits but not to their ailments, see ascended.lua.
		add("hit", n("TotalDPS") * count * (states.ascended and not (more and more.minion) and states.ascended.hits or 1), { duration = lasting and o.Duration or nil, interval = lasting and interval or nil,
			lasting = lasting and true or false, count = count })
		-- Of the rest an enemy only suffers from the strongest one, however many cause it.
		add("damage over time", n("TotalDot"), { kind = "dot", duration = o.Duration, interval = interval, lasting = o.Duration and true or false })
		for _, ailment in ipairs({ "Bleed", "Ignite", "Poison" }) do
			local least, most = 0, 0
			local hand = o.MainHand or o
			for _, kind in ipairs(damageTypes) do
				least = least + (tonumber(o[ailment .. kind .. "Min"] or hand[ailment .. kind .. "Min"]) or 0)
				most = most + (tonumber(o[ailment .. kind .. "Max"] or hand[ailment .. kind .. "Max"]) or 0)
			end
			-- The strongest one counts, so critical hits count more than their share, but PoB takes hits without a pause for it.
			local crit = (tonumber(o.CritChance or hand.CritChance) or 0) / 100
			local sure = 1 - (1 - crit) ^ m_max(n(ailment .. "StackPotential"), 1)
			add(ailment:lower(), n(ailment .. "DPS"), { kind = "ailment", chance = n(ailment .. "Chance") / 100, hits = perHit,
				crit = crit, critShare = sure, critWorth = tonumber(o.CritMultiplier or hand.CritMultiplier) or 1,
				together = not o.HitSpeed and (o.Speed or 0) > 0 and perHit / o.Speed or 1,		-- hits of one use
				duration = n(ailment .. "Duration"), least = most > 0 and least / most or 1,
				roll = (tonumber(o[ailment .. "StacksMax"]) or 1) <= 1 and n(ailment .. "RollAverage") / 100 or nil })
		end
		add("impale", n("ImpaleDPS") * count, { count = count })
	end
	deals(o, data, 1)
	local minion, minions = env.minion, nil
	if minion and minion.mainSkill then
		local used, out = minion.mainSkill, o.Minion
		local count, need = minionCount(env, skill)
		local using = used.activeEffect.grantedEffect
		minions = { name = minion.minionData.name, gem = skill.activeEffect.gemData and skill.activeEffect.gemData.name or effect.name, skill = using.name, id = using.id, count = count, need = need or "",
			typed = calcs.getActiveSkillCount(skill), level = minion.level, dps = out.TotalDPS or 0, combined = out.CombinedDPS or 0,
			speed = out.Speed or 0, cooldown = out.Cooldown or 0, range = minion.minionData.attackRange or 0,
			melee = using.skillTypes[SkillType.Melee] and true or false, onlyAverage = used.skillData.showAverage and true or false,
			commanded = used.skillModList:Flag(used.skillCfg, "Condition:CommandableSkill") and true or false,
			later = (skill.activeEffect.srcInstance.skillMinionSkill or 1) > 1, noAttackTime = minion.minionData.attackTime == 0 }
		if used.activeEffect.statSet.skillFlags.disable then t_insert(problems, used.disableReason or "the minion cannot use its skill") end
		-- With no known number the damage of one shows what is left out.
		deals(out, used.skillData, need and m_max(count, 1) or count, { minion = true }, used)
	end
	local reasons = list()
	for _, name in ipairs({ "Str", "Dex", "Int" }) do
		local need, have = n("Req" .. name), n(name)
		if need > have then t_insert(reasons, { name, need - have }) end
	end
	local missing = 0
	for _, r in ipairs(reasons) do missing = missing + r[2] end
	local hits = list()
	for _, kind in ipairs(damageTypes) do t_insert(hits, n(kind .. "MaximumHitTaken")) end
	-- PoB lets Barrage repeat every attack, but it only empowers the next one.
	local mods, empower = skill.skillModList, nil
	if skill.skillTypes[SkillType.Barrageable] and mods:Flag(nil, "SequentialProjectiles") and mods:Sum("BASE", skill.skillCfg, "BarrageRepeats") > 0 then
		for _, other in ipairs(env.player.activeSkillList) do
			local effect = other.activeEffect.grantedEffect
			if effect.id == "BarragePlayer" then
				local level = effect.levels[other.activeEffect.level] or {}
				local extra = effect.statSets[1].levels[other.activeEffect.level]
				local wait = (level.cooldown or 2) + (extra and extra[1] or 410) / 100 / m_max(o.Speed or 1, 0.1)
				empower = { name = "Barrage", more = 1 + mods:Sum("BASE", skill.skillCfg, "BarrageRepeats") * calcLib.mod(mods, skill.skillCfg, "BarrageRepeatDamage"),
					cast = effect.castTime / calcLib.mod(other.skillModList, other.skillCfg, "Speed"),
					wait = wait / calcLib.mod(other.skillModList, other.skillCfg, "CooldownRecovery") }
			end
		end
	end
	-- What a gem like Cast on Critical triggers. Somebody has to use another skill for it all
	-- the time, and pays for that one.
	local trigger
	if skill.triggeredBy and d.skills[skill.triggeredBy.grantedEffect.id] and data.energyPerCastTimeMs then
		local cached = data.triggerSourceUUID and GlobalCache.cachedData[env.mode] and GlobalCache.cachedData[env.mode][data.triggerSourceUUID]
		local source = cached and cached.Env.player
		playerEnv = cached and cached.Env
		local paid = source and source.output or {}
		trigger = { used = effect.name, works = data.triggered and true or false, rate = tonumber(o.SkillTriggerRate) or 0,
			source = source and source.mainSkill.activeEffect.grantedEffect.name or "", message = skill.infoMessage or "",
			reach = source and BF_REACH(paid, source.mainSkill),
			mana = (tonumber(paid.ManaPerSecondCost) or 0) + (tonumber(paid.ManaPercentPerSecondCost) or 0) / 100 * n("Mana"),
			life = (tonumber(paid.LifePerSecondCost) or 0) + (tonumber(paid.LifePercentPerSecondCost) or 0) / 100 * n("Life"),
			speed = tonumber(paid.Speed) or 0, energy = tonumber(o.EnergyPerSecond) or 0, most = tonumber(o.MaxEnergy) or 0 }
	end
	-- Skills cast beside the main one whenever they are ready: they cost time and mana.
	-- Frost Bomb leaves a cold infusion behind every time. Living Bomb a fire infusion as soon as
	-- the enemy has taken twice its ailment threshold, and only one bomb sticks to it at a time.
	-- What a trap does and throwing it are two skills. PoB calculates the first and does not
	-- know the cooldown and the price of the second.
	local trapCooldown
	local lifeLost, manaLost = 0, 0		-- to supports, per second
	local function sacrifices(group, uses)
		for _, price in ipairs(supportsIn(group, SACRIFICES)) do
			if n("Life") < 100 then t_insert(problems, "has no life to sacrifice") end
			lifeLost = lifeLost + uses * n("Life") * ((price.life or 0) + (price.felling or 0) * math.floor(n("Rage") / 5))
			manaLost = manaLost + uses * n("Mana") * (price.mana or 0)
		end
	end
	sacrifices(skill.socketGroup, (o.Speed or 0) / (data.averageBurstHits or 1))
	-- Once the armour of the enemy is gone it stays away for 15 seconds. How much a hit breaks is only
	-- known for skills with a fixed number, PoB has none for the supports.
	local breaking = 0
	do
		local part = 0
		for _, way in ipairs(allChargeWays(env)) do if way.event == "breakArmour" then part = part + way.chance end end
		breaking = hitsPerSecond(o) * (n("ArmourBreakPerHit") + part * (tonumber(o.AverageHit or (o.MainHand or {}).AverageHit) or 0) * calcLib.mod(skill.skillModList, skill.skillCfg, "ArmourBreakPerHit"))
	end
	local placed = 0		-- share of the time that a banner stands
	local freezes, electrocutes = eventRate(o, "Freeze", hitsPerSecond(o)), eventRate(o, "Electrocute", hitsPerSecond(o))
	-- Runic Ward for the skill itself, for example with Scouring Flame. Only what is left makes infusions.
	local wardCost = (n("WardPerSecondCost") + n("WardPercentPerSecondCost") / 100 * n("Ward")) / (data.averageBurstHits or 1)
	local wardGain = n("Ward") >= n("WardCost") and n("WardRegenRecovery") or 0
	local beside, busy, besideMana = list(), o.InfernalCryCooldown and o.InfernalCryCastTime / (o.InfernalCryCooldown + o.InfernalCryCastTime) or 0, 0
	for _, other in ipairs(env.player.activeSkillList) do
		local effect = other.activeEffect.grantedEffect
		if effect.skillTypes[SkillType.ThrowsTrap] and other ~= skill and other.activeEffect.srcInstance == skill.activeEffect.srcInstance then
			local level = effect.levels[other.activeEffect.level] or {}
			trapCooldown = (level.cooldown or 0) / calcLib.mod(other.skillModList, other.skillCfg, "CooldownRecovery")
			for _, again in ipairs(supportsIn(skill.socketGroup, REARMED)) do trapCooldown = trapCooldown / (1 + again) end
			trapCooldown = trapCooldown > 0 and trapCooldown or nil
			besideMana = besideMana + (level.cost and level.cost.Mana or 0) * calcLib.mod(other.skillModList, other.skillCfg, "ManaCost", "Cost") / m_max(trapCooldown or 1, 1)
		end
		if effect.id == "ArmourBreakerPlayer" and other ~= skill and other.socketGroup and other.socketGroup.enabled and other.socketGroup ~= playerGroup
				and not other.activeEffect.statSet.skillFlags.disable then		-- as many strikes as it takes, and again when the armour is back
			local each = calcLib.val(other.skillModList, "ArmourBreakPerHit", other.skillCfg)
			local time = effect.castTime / m_max(env.player.weaponData1.AttackRate or 1, 0.1) / calcLib.mod(other.skillModList, other.skillCfg, "Speed") + 0.15
			local strikes = each > 0 and m_max(math.ceil(calcLib.val(env.enemyDB, "Armour") / each / 0.9), 1) or 0		-- one in ten misses
			if strikes > 0 then
				local every = BROKEN + strikes * time
				breaking = breaking + calcLib.val(env.enemyDB, "Armour") / (strikes * time)
				busy = busy + strikes * time / every
				besideMana = besideMana + strikes * (effect.levels[other.activeEffect.level].cost.Mana or 0) * calcLib.mod(other.skillModList, other.skillCfg, "ManaCost", "Cost") / every
				t_insert(beside, { name = effect.name, makes = "", every = every })
			end
		end
		if effect.id == "EngagePlayer" and other ~= skill and other.socketGroup and other.socketGroup.enabled and other.socketGroup ~= playerGroup
				and not other.activeEffect.statSet.skillFlags.disable then
			-- Parry, then stab: that brings several Frenzy Charges at once. If the weapon cannot parry, one in the
			-- second weapon set can, see the guide.
			local set = effect.statSets[1].levels[other.activeEffect.level]
			local time = PARRY.time + 1 / m_max(env.player.weaponData1.AttackRate or 1, 0.1) / calcLib.mod(other.skillModList, other.skillCfg, "Speed")
			busy = busy + time / PARRY.every
			besideMana = besideMana + (effect.levels[other.activeEffect.level].cost.Mana or 0) * calcLib.mod(other.skillModList, other.skillCfg, "ManaCost", "Cost") / PARRY.every
			t_insert(beside, { name = effect.name, makes = "frenzy", every = PARRY.every / (set and set[1] or 3) })
			groupOf[beside[#beside]] = other.socketGroup
		end
		local makes = effect.id == "FrostBombPlayer" and "cold" or effect.id == "LivingBombPlayer" and "fire"
			or effect.id == "SiphoningStrikePlayer" and not other.activeEffect.statSet.skillFlags.disable and "power"
		if effect.id == "SiphonElementsPlayer" and other.socketGroup and other.socketGroup.enabled then
			local hits = hitsPerSecond(o)
			for kind, rate in pairs({ cold = freezes, fire = hits * m_min(m_max(n("IgniteChancePerHit"), n("IgniteChance")), 100) / 100,
					lightning = hits * m_min(m_max(n("ShockChancePerHit"), n("ShockChance")), 100) / 100 }) do
				if rate > 0 then t_insert(beside, { name = effect.name, makes = kind, every = 1 / (SIPHONED * rate) }) end
			end
		end
		if effect.id == "PoweredByVerisiumPlayer" and other.socketGroup and other.socketGroup.enabled then
			-- four infusions of any kind, as often as the Runic Ward pays for them
			local level = effect.levels[other.activeEffect.level] or {}
			local cost = (level.cost and level.cost.Ward or 0) / calcLib.mod(other.skillModList, other.skillCfg, "WardCostEfficiency", "CostEfficiency")
			local left = wardGain - wardCost
			if n("Ward") >= cost and left > 0 then
				local cast = effect.castTime / calcLib.mod(other.skillModList, other.skillCfg, "Speed")
				local every = m_max((level.cooldown or 7) / calcLib.mod(other.skillModList, other.skillCfg, "CooldownRecovery"), cost / left, cast)
				local set = effect.statSets[1].levels[other.activeEffect.level]
				busy = busy + cast / every
				t_insert(beside, { name = effect.name, makes = "any", every = every / (set and set[1] or 4) })
			end
		end
		local byHand = other ~= skill and other.socketGroup and other.socketGroup.enabled and other.socketGroup ~= playerGroup
		local again, lasts
		local takes
		if byHand and not makes then again, lasts, takes = usedEvery(env, other, freezes, electrocutes) end
		if again and lasts and not BF_OF_PASSIVES[effect.id] then placed = m_min(1, lasts / again) end
		if byHand and (makes or again) then
			local level = effect.levels[other.activeEffect.level] or {}
			local base = effect.castTime
			if effect.skillTypes[SkillType.Attack] then base = 1 / m_max(env.player.weaponData1.AttackRate or 1, 0.1) end
			local cast = takes or base / calcLib.mod(other.skillModList, other.skillCfg, "Speed")
			local every = again
			if again then
				every = m_max(again, cast)
			elseif makes == "power" then
				-- takes the shock away from the enemy, so the main skill has to shock it again
				local shocks = hitsPerSecond(o) * m_min(m_max(n("ShockChancePerHit"), n("ShockChance")), 100) / 100
				every = shocks > 0 and m_max(BY_HAND, 1 / shocks) or math.huge
			elseif makes == "cold" then
				every = m_max((level.cooldown or 6) / calcLib.mod(other.skillModList, other.skillCfg, "CooldownRecovery"), cast)
			else
				every = m_max(cast + 1 / m_max(n("Speed"), 0.01), 2 * n("EnemyAilmentThreshold") / m_max(n("TotalDPS"), 1))
			end
			busy = busy + cast / every
			sacrifices(other.socketGroup, 1 / every)
			besideMana = besideMana + (level.cost and level.cost.Mana or 0) * calcLib.mod(other.skillModList, other.skillCfg, "ManaCost", "Cost") / every
			-- The storm eats 1 % of all mana a second, and 30 % of what was spent in it, again and again.
			if effect.id == "ManaTempestPlayer" then besideMana = besideMana + 0.01 * n("Mana") + 0.3 * TEMPEST / 2 * n("ManaPerSecondCost") end
			t_insert(beside, { name = effect.name, makes = makes or "", every = every, lasts = BF_OF_PASSIVES[effect.id] and lasts or nil })
			groupOf[beside[#beside]] = other.socketGroup
		end
	end
	table.sort(beside, function(a, b) return a.name .. a.makes < b.name .. b.makes end)
	local curses, marks = 0, 0
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		local gem = leader(group)
		if gem then
			local types = gem.grantedEffect.skillTypes
			if types[SkillType.Mark] then marks = marks + 1
			elseif types[SkillType.AppliesCurse] and (i > 1 or skill.activeEffect.grantedEffect ~= gem.grantedEffect) then curses = curses + 1 end
		end
	end
	-- A full mana flask has 75 charges, and they are for a fight of 30 seconds. See FLASK_BOOST in realism.py.
	local flaskCharges = 75 / 30
	for _, way in ipairs(allChargeWays(env)) do if way.event == "manaFlask" then flaskCharges = flaskCharges + way.chance end end
	local breaks, armour = 0, calcLib.val(env.enemyDB, "Armour")
	if brokenArmour then breaks, armour = nil, nil
	elseif breaking > 0 and armour > 0 then breaks = 1 / (armour / breaking + BROKEN) end
	-- Remnants are only fetched if something is missing.
	local often = states.ascended and states.ascended.uses or 1		-- a passive can give back a skill that has to wait
	local manaCost = often * ((n("ManaPerSecondCost") + n("ManaPercentPerSecondCost") / 100 * n("Mana")) / (data.averageBurstHits or 1) + manaLost)
	local lifeSpent = often * (lifeLost + n("LifePerSecondCost") + n("LifePercentPerSecondCost") / 100 * n("Life"))
	local manaGain, lifeGain = n("ManaRegenRecovery") + n("ManaLeechGainRate") + n("ManaOnHitRate"),
		m_max(n("LifeRegenRecovery"), 0) + n("LifeLeechGainRate") + n("LifeOnHitRate")
	local fetched
	for kind, remnant in pairs(remnantsOf(env)) do
		local missing = kind == "mana" and manaCost * (1 - busy) + besideMana - manaGain - flaskRate("mana", build.characterLevel) or lifeSpent - lifeGain
		local count = m_max(m_min(missing / remnant.gives, remnant.rate), 0)
		if count > 0 then
			busy = 1 - (1 - busy) / (1 + count * remnant.time)
			fetched = fetched or {}
			fetched[kind] = count * remnant.gives
			if kind == "mana" then manaGain = manaGain + fetched.mana else lifeGain = lifeGain + fetched.life end
		end
	end
	return {
		fetched = fetched,
		breaks = breaks, flaskCharges = flaskCharges,
		sources = sources, ehp = n("TotalEHP"), maxHits = hits, life = n("Life"), mana = n("Mana"), energyShield = n("EnergyShield"),
		-- a burst like Eviscerate costs mana once, but PoB counts its strikes as uses
		manaCost = manaCost * (1 - busy) + besideMana,
		besideMana = besideMana,
		manaGain = manaGain,
		wardCost = wardCost * (1 - busy), wardGain = wardGain,
		flaskMana = flaskRate("mana", build.characterLevel),
		-- who loses more life than comes back has to pay for that too, for example with Berserk
		-- What Demon Form burns is not in here, see demonForm.
		lifeCost = lifeSpent + m_max(-n("LifeRegenRecovery") - (demon and demon.flames * DEMONFLAME or 0), 0),
		flaskLife = flaskRate("life", build.characterLevel),
		lifeGain = lifeGain,
		spirit = n("Spirit"), spiritUsed = n("Spirit") - (tonumber(o.SpiritUnreserved) or n("Spirit")),
		curses = curses, curseLimit = o.EnemyCurseLimit or 1, marks = marks, markLimit = o.EnemyMarkLimit or 1,
		resists = { n("FireResist"), n("ColdResist"), n("LightningResist") }, chaosResist = n("ChaosResist"),
		chaosImmune = env.modDB:Flag(nil, "ChaosInoculation") and true or false,
		missingAttributes = missing, missingBy = reasons, problems = problems,
		holds = releaseTime(skill) > 0 and o.HitTime or nil, release = releaseTime(skill),
		speed = o.Speed or 0, hitSpeed = o.HitSpeed or 0, cooldown = o.Cooldown or 0, crit = n("CritChance"),
		onlyAverage = onlyAverage,
		hitChance = n("HitChance"), area = tonumber(o.AreaOfEffectRadiusMetres) or 0,
		area2 = tonumber(o.AreaOfEffectRadiusSecondaryMetres) or 0, combined = n("CombinedDPS"),
		movement = n("EffectiveMovementSpeedMod"), minions = minions,
		freezes = freezes, electrocutes = electrocutes, placed = placed, rage = o.Rage,
		stuns = eventRate(o, "HeavyStun", hitsPerSecond(o)), empower = empower, pack = BF_PACK(env),
		trigger = trigger,
		busy = m_min(busy, 0.9), beside = beside, trapCooldown = trapCooldown,
	}
end

local function prepareMinions(env)
	local skill = env.player.mainSkill
	-- PoB asks if a support fits the gem. The gem of a spectre takes everything, so
	-- a support for spells also helped a wolf that only bites.
	local used = d.skills[minionSkills(skill.minion.type)[skill.activeEffect.srcInstance.skillMinionSkill or 1]]
	if used then skill.minionSkillTypes = used.skillTypes end
	-- "Minions deal more damage if you've hit recently" looks at the hits of the
	-- minion, but means those of the character.
	local mods = env.modDB.mods.MinionModifier
	if mods and not skill.skillTypes[SkillType.Damage] and not usesBeside() then
		local kept = {}
		for _, mod in ipairs(mods) do
			local needsHit = false
			for _, tag in ipairs(type(mod.value) == "table" and mod.value.mod or {}) do
				needsHit = needsHit or tag.type == "Condition" and tag.var == "HitRecently" and not tag.neg
			end
			if not needsHit then t_insert(kept, mod) end
		end
		env.modDB.mods.MinionModifier = kept
	end
end

local charges = {}		-- kind -> how many the character has on average
local infusing = 0			-- infusions that the main skill consumes per second, if it has just taken one, see infusedFacts
local infusedFlag			-- the setting for a skill that has just taken one
local forgedShare			-- how many uses find enough Rage for Rageforged, nil: all of them
local damageOnly = false	-- leave out effective HP and the largest hits, that is almost half of the work. The caller has it from another run
local RECENTLY = 4			-- seconds
local function costsWard(skill)		-- does every use of it take Runic Ward?
	local level = skill.activeEffect.grantedEffect.levels[skill.activeEffect.level]
	local cost = level and level.cost or {}
	return (cost.Ward or cost.WardPercent) and true
		or next(cost) and skill.skillModList:Sum("BASE", skill.skillCfg, "WardCost", "WardCostBase", "WardCostAsPercentOfManaCost", "WardCostAsPercentOfLifeCost") > 0
end
local function calculate(conditions, onlyDamage)
	wipeGlobalCache()
	build.outputRevision = (build.outputRevision or 0) + 1
	local env = calcs.initEnv(build, "CALCULATOR", conditions and { conditions = conditions } or nil)
	for kind, count in pairs(charges) do
		env.modDB:NewMod("Condition:Use" .. kind .. "Charges", "FLAG", true, "Finder")
		env.modDB:NewMod(kind .. "Charges", "OVERRIDE", count, "Finder")
	end
	for _, rule in ipairs(states.ascended or {}) do
		for _, mod in ipairs(rule.mods) do env.modDB:AddMod(mod) end
	end
	for name, value in pairs(states) do
		local enemy = name ~= "ascended" and name:match("^enemy (.+)")
		local db = enemy and env.enemyDB or env.modDB
		if name ~= "ascended" then db:NewMod(enemy or name, value == true and "FLAG" or "BASE", value, "Finder") end
	end
	if infusing > 0 then env.modDB:NewMod("Condition:InfusionConsumedRecently", "FLAG", true, "Finder") end
	if brokenArmour then
		env.enemyDB:NewMod("Condition:ArmourFullyBroken", "FLAG", true, "ArmourBreak")
		env.enemyDB:NewMod("Armour", "OVERRIDE", 0, "ArmourBreak", { type = "GlobalEffect", effectType = "Debuff", effectName = "ArmourBreak" })
	end
	if infusedFlag then env.modDB:NewMod(infusedFlag, "FLAG", true, "Finder") end
	local wardSpent = costsWard(env.player.mainSkill)		-- what is always spent does not protect anybody
	for _, group in ipairs(build.skillsTab.socketGroupList) do
		local gem = group.enabled and leader(group)
		wardSpent = wardSpent or gem and gem.name == "Powered by Verisium"
	end
	if wardSpent then
		env.modDB:NewMod("WardBypass", "BASE", 100, "Finder")
		env.modDB:NewMod("Condition:MissingRunicWard", "FLAG", true, "Finder")
	end
	if staff then		-- it took all charges, so nobody has them any more, but they are in the staff
		env.modDB:NewMod("Condition:UsePowerCharges", "FLAG", true, "Finder")
		env.modDB:NewMod("PowerCharges", "OVERRIDE", 0, "Finder")
		env.modDB:NewMod("Multiplier:RemovablePowerCharge", "BASE", staff.charges, "Finder")
	end
	if env.player.mainSkill.minion then prepareMinions(env) end
	calcs.perform(env, onlyDamage or damageOnly)
	return env
end

-- "If you haven't dealt a critical hit recently": PoB assumes that nothing has
-- happened and grants all of these, even to a build that crits all the time.
local happens = { "CritRecently", "BeenHitRecently", "DodgeRolledRecently" }
local isHappening = {}
for _, name in ipairs(happens) do isHappening[name] = true end
local calmCache = setmetatable({}, { __mode = "k" })
local function wantsCalm(modList)
	if not modList then return false end
	local known = calmCache[modList]
	if known == nil then
		known = false
		for _, mod in ipairs(modList) do
			for _, tag in ipairs(mod) do
				if tag.type == "Condition" and tag.neg then
					for _, name in ipairs(tag.varList or { tag.var }) do
						if isHappening[name] then known = true end
					end
				end
			end
		end
		calmCache[modList] = known
	end
	return known
end

-- The weaker defence of two runs counts. One that left it out (damageOnly) says nothing about it.
local function defence(one, other)
	if one.ehp == 0 or other.ehp == 0 then
		local full = one.ehp == 0 and other or one
		return full.ehp, full.maxHits
	end
	local hits = list()
	for i, most in ipairs(one.maxHits) do t_insert(hits, m_min(most, other.maxHits[i])) end
	return m_min(one.ehp, other.ehp), hits
end

local lastEnv, plainFacts
local function cautiousFacts()
	local env = calculate()
	lastEnv = env
	local result = facts(env)
	plainFacts = result
	result.hopefulHit = tonumber(env.player.output.TotalDPS) or 0
	local calm = false
	for _, node in pairs(env.allocNodes) do calm = calm or wantsCalm(node.modList) end
	for _, item in pairs(env.player.itemList) do calm = calm or wantsCalm(item.modList or item.baseModList) end
	if not calm then return result end
	-- Once as if nothing happened, once as if everything did: the weaker one counts.
	local other = facts(calculate(happens))
	local function total(f)
		local sum = 0
		for _, source in ipairs(f.sources) do sum = sum + source.dps end
		return sum
	end
	local weaker = total(other) < total(result) and other or result
	weaker.ehp, weaker.maxHits = defence(other, result)
	weaker.hopefulHit = result.hopefulHit
	return weaker
end

-- Some helpers only work for a part of the time, PoB counts them always. PARTIAL gives
-- the share of the time. false: so little that it is not worth asking.
local function canParry()		-- does anything in the hands allow it?
	local items, slots = build.itemsTab.items, build.itemsTab.slots
	for _, gems in ipairs({ itemLib.getDefaultSkills(items[slots["Weapon 1"].selItemId], items[slots["Weapon 2"].selItemId]) }) do
		for _, gem in pairs(gems) do if type(gem) == "table" and gem.name == "Parry" then return true end end
	end
	return false
end
local OFFERING = 0.7		-- the boss sometimes destroys the spike, estimated
local function onSkeleton()		-- offerings need a skeleton to stand on
	for _, group in ipairs(build.skillsTab.socketGroupList) do
		local gem = group.enabled and leader(group)
		if gem and gem.name:match("^Skeletal") then return OFFERING end
	end
	for slot in pairs(usedSlots) do
		local item = build.itemsTab.items[slot.selItemId]
		for _, skill in ipairs(item and item.grantedSkills or {}) do
			local effect = d.skills[skill.skillId]
			if effect and effect.name:match("^Skeletal") then return OFFERING end
		end
	end
	return 0
end
local PARTIAL = {
	["Scavenged Plating"] = function(f) return m_min(1, 10 * (f.breaks or 0)) end,
	-- A stage for every half of the mana that is spent inside of the sigil, for almost 12 seconds.
	["Sigil of Power"] = function(f)
		local stages = 0
		local each = f.manaCost > 0 and 0.5 * f.mana / f.manaCost or math.huge
		for stage = 1, 4 do stages = stages + m_max(1 - stage * each / SIGIL, 0) end
		return stages / 4
	end,
	["Demon Form"] = function(f) return f.demonShare or 0 end,
	["War Banner"] = function(f) return f.placed end, ["Defiance Banner"] = function(f) return f.placed end,
	["Dread Banner"] = function(f) return f.placed end,
	["Pain Offering"] = onSkeleton, ["Soul Offering"] = onSkeleton,
	["Charged Staff"] = function(f) return f.staff or 0 end,
	["Sniper's Mark"] = false,			-- helps one critical hit, then somebody has to mark again
	["Freezing Mark"] = function(f) return m_min(1, MARK_BUFF * f.freezes) end,
	["Voltaic Mark"] = function(f) return m_min(1, MARK_BUFF * f.electrocutes) end,
}

local function damageOf(f)
	local sum = 0
	for _, source in ipairs(f.sources) do sum = sum + source.dps end
	return sum
end

local function snapshot(f)		-- the numbers as they are now, mix() changes the sources
	local copy = { damage = damageOf(f), each = {} }
	for key, value in pairs(f) do if type(value) == "number" then copy[key] = value end end
	for _, source in ipairs(f.sources) do copy.each[source.name] = source.dps end
	return copy
end

-- one for this share of the time, other for the rest. If one is already a mix, because something else
-- does not work all the time either, from is the run without any pause: both shares count then.
local function mix(one, other, share, from)
	from = from or snapshot(one)
	local mixed, rest, away = {}, {}, 1 - share
	for key, value in pairs(one) do
		local old, new = from[key], other[key]
		mixed[key] = value
		if type(value) == "number" and type(old) == "number" and type(new) == "number" and value ~= math.huge and old ~= math.huge then
			mixed[key] = value == old and share * value + away * new or value + away * (new - old)
		end
	end
	mixed.ehp, mixed.maxHits = defence(one, other)
	for _, source in ipairs(other.sources) do rest[source.name] = source end
	mixed.sources = list()
	for _, source in ipairs(one.sources) do
		local old, new = from.each[source.name] or 0, rest[source.name] and rest[source.name].dps or 0
		rest[source.name] = nil
		source.dps = old > 0 and source.dps * (share + away * new / old) or source.dps + away * new
		t_insert(mixed.sources, source)
	end
	for _, source in ipairs(other.sources) do
		if rest[source.name] then
			source.dps = away * source.dps
			t_insert(mixed.sources, source)
		end
	end
	return mixed
end

-- Charges. PoB only knows "yes" or "no". What gives them is written in words, and only
-- what works against a boss who stays alive counts.
local CHARGES = { "Power", "Frenzy", "Endurance" }
local WAYS = {		-- pattern, what has to happen
	{ "^(%d+)%% chance to gain an? (%a+) charge on critical hit", "crit" },
	{ "^(%d+)%% chance to gain an? (%a+) charge on hit$", "hit" },
	{ "^(%d+)%% chance to gain an? (%a+) charge when you stun", "stun" },
	{ "^(%d+)%% chance when you gain an? (%a+) charge to gain an additional", "more" },
	{ "^(%d+)%% chance when collecting an elemental infusion to gain an", "infusionMore" },
	{ "^skills have (%d+)%% chance to not remove elemental infusions but still count as consuming them$", "infusionKeep" },
}
local function chargeWays(line, found)
	line = line:lower()
	if line:find("remnant", 1, true) then
		for pattern, event in pairs({ ["^remnants you create have (%d+)%% increased effect$"] = "remnantEffect",
				["^(%d+)%% chance to create an additional remnant$"] = "remnantMore",
				["^(%d+)%% chance for remnants you create to grant their effects twice$"] = "remnantTwice",
				["^remnants can be collected from (%d+)%% further away$"] = "remnantReach" }) do
			local number = line:match(pattern)
			if number then t_insert(found, { event = event, chance = tonumber(number) / 100 }) end
		end
		if line:find("^remnants you create reappear once") then t_insert(found, { event = "remnantAgain", chance = 1 }) end
	end
	if line:find("withered", 1, true) then
		local chance, lasts = line:match("(%d+)%% chance to inflict withered for (%d+) seconds on hit")
		if chance then t_insert(found, { event = "wither", chance = tonumber(chance) / 100, lasts = tonumber(lasts), spell = line:find("^spells") ~= nil }) end
		lasts = line:match("^inflict withered for (%d+) seconds on hit with this weapon$")
		if lasts then t_insert(found, { event = "wither", chance = 1, lasts = tonumber(lasts) }) end
		if line == "withered you inflict has infinite duration" then t_insert(found, { event = "witherStays" }) end
		if line == "withered does not expire on enemies ignited by you" then t_insert(found, { event = "witherStays", ignited = true }) end
	end
	if not line:find("charge", 1, true) and not line:find("infusion", 1, true) and not line:find("rage", 1, true) and not line:find("glory", 1, true)
		and not line:find("armour", 1, true) and not line:find("charges per second", 1, true) then return end
	local breaks = line:match("^break armour equal to (%d+)%% of hit damage dealt$")
	if breaks then t_insert(found, { event = "breakArmour", chance = tonumber(breaks) / 100 }) end
	local gained = line:match("^mana flasks gain ([%d%.]+) charges per second$")
	if gained then t_insert(found, { event = "manaFlask", chance = tonumber(gained) }) end
	local glory = line:match("^(%d+)%% increased glory generation for banner skills$")
	if glory then t_insert(found, { event = "bannerGlory", chance = tonumber(glory) / 100 }) end
	glory = line:match("^banners gain (%d+) glory per second$")
	if glory then t_insert(found, { event = "gloryEverySecond", chance = tonumber(glory) }) end
	glory = line:match("^skills which require glory generate (%d+) glory every 2 seconds$")
	if glory then t_insert(found, { event = "gloryEverySecond", chance = tonumber(glory) / 2 }) end
	local rage = line:match("^gain (%d+) rage on melee hit$") or line:match("^gain (%d+) rage on hit$")
	if rage then t_insert(found, { event = "rageOnHit", chance = tonumber(rage) }) end
	if line == "gain 1 rage when your hit ignites a target" then t_insert(found, { event = "rageOnIgnite", chance = 1 }) end
	if line:find("consumed an elemental infusion recently", 1, true) then t_insert(found, { event = "infusionRecent" }) end
	if line == "when collecting an elemental infusion, gain another different elemental infusion" then t_insert(found, { event = "infusionOther" }) end
	for _, way in ipairs(WAYS) do
		local chance, kind = line:match(way[1])
		if chance then t_insert(found, { event = way[2], kind = kind, chance = tonumber(chance) / 100 }) end
	end
	local kind = line:match("^gain an? (%a+) charge when you heavy stun")
	if kind then t_insert(found, { event = "stun", kind = kind, chance = 1 }) end
	kind = line:match("consumes? an? (%a+) charges? if") or line:match("consumes? all y?o?u?r? ?(%a+) charges")
		or line:match("consumes? an? (%a+) charges if able")
	if kind then t_insert(found, { event = "spend", kind = kind }) end
	if line:find("^deflecting grants a frenzy charge if you haven't deflected recently") then t_insert(found, { event = "deflect", kind = "frenzy", chance = 1 }) end
	if line == "gain power charges instead of frenzy charges" then t_insert(found, { event = "resonance" }) end
	if line == "gain an additional charge when you gain a charge" then t_insert(found, { event = "double" }) end
	if line == "gain a power charge when you consume an elemental infusion" then t_insert(found, { event = "infusion", kind = "power", chance = 1 }) end
end

-- Supports say it in numbers that PoB does not read. A boss has a Power of 20.
local BOSS_POWER = 20
local SUPPORT_WAYS = {
	["Armour Break II"] = { event = "broken", kind = "endurance", chance = 0.10 * BOSS_POWER },
	["Armour Break III"] = { event = "broken", kind = "endurance", chance = 0.10 * BOSS_POWER },
	["Enduring Impact I"] = { event = "stun", kind = "endurance", chance = 0.10 * BOSS_POWER },
	["Enduring Impact II"] = { event = "stun", kind = "endurance", chance = 0.15 * BOSS_POWER },
	["Perfected Endurance"] = { event = "perfect", kind = "endurance", chance = 1 },
}
local MORE_CHARGES = {		-- chance of one more, chance of one more of any kind
	["Charge Profusion I"] = { 0.30, 0 }, ["Charge Profusion II"] = { 0.30, 0.15 },
}
-- Rage for every melee hit of the supported skill, or a part of the most one can have.
local RAGE_SUPPORTS = { ["Rage I"] = { gain = 3 }, ["Rage II"] = { gain = 5 }, ["Rage III"] = { gain = 5 }, ["Medved's Felling"] = { part = 0.2 } }
-- Rage that one use takes, on average, for 35 % more damage.
local RAGEFORGED = { ["Rageforged I"] = 10, ["Rageforged II"] = 7 }
local KEEPS_CHARGES = { ["Perpetual Charge"] = 0.25 }
supportsIn = function(group, known)
	local found = {}
	for _, gem in ipairs(group and group.enabled and group.gemList or {}) do
		local rule = gem.enabled and gem.gemData and gem.gemData.grantedEffect.support and known[gem.gemData.name]
		if rule then t_insert(found, rule) end
	end
	return found
end
-- Of the charges that a skill spends some stay. How many uses one of them pays for.
local function perCharge(group)
	return 1 / (1 - (supportsIn(group, KEEPS_CHARGES)[1] or 0))
end

local nodeWays, itemWays = setmetatable({}, { __mode = "k" }), setmetatable({}, { __mode = "k" })
allChargeWays = function(env)
	local all = {}
	local function add(cache, key, read)
		local ways = cache[key]
		if not ways then
			ways = {}
			read(ways)
			cache[key] = ways
		end
		for _, way in ipairs(ways) do t_insert(all, way) end
	end
	for _, node in pairs(env.allocNodes) do
		add(nodeWays, node, function(ways) for _, line in ipairs(node.sd or {}) do chargeWays(line, ways) end end)
	end
	for _, item in pairs(env.player.itemList) do
		add(itemWays, item, function(ways)
			for _, group in ipairs({ item.enchantModLines, item.runeModLines, item.implicitModLines, item.explicitModLines }) do
				for _, line in ipairs(group or {}) do
					if item:CheckModLineVariant(line) then
						chargeWays(line.range and itemLib.applyRange(line.line, line.range) or line.line, ways)
					end
				end
			end
		end)
	end
	return all
end

-- Skills and supports in use that spend charges of a kind never let them pile up.
local function spends(kind)
	kind = kind:lower() .. " charge"
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		for _, gem in ipairs(group.enabled and group.gemList or {}) do
			local effect = gem.gemData and gem.gemData.grantedEffect or gem.grantedEffect
			local text = (effect and effect.description or ""):lower():gsub("(%a+) and/or (%a+) (charges?)", "%1 %3 and %2 %3")
			for sentence in text:gmatch("[^%.]+") do
				if (sentence:find("consum") or sentence:find("expend")) and sentence:find(kind, 1, true) then
					return effect.name
				end
			end
		end
	end
end

-- What one skill does per second that can bring charges. Totems hit on their own account.
local PERFECT_TIMING = { ["Perfect Strike"] = 0.5, ["Snipe"] = math.huge, ["Gathering Storm"] = math.huge }	-- most uses per second
local PERFECT = 0.75		-- how often a player gets it right, estimated, the same as in game.py
local function charging(env)
	local o, used = env.player.output, env.player.mainSkill.activeEffect
	if used.statSet.skillFlags.totem then return { hit = 0, crit = 0, stun = 0, perfect = 0 } end
	local hits, most = hitsPerSecond(o), PERFECT_TIMING[used.grantedEffect.name]
	return { hit = hits, crit = hits * (tonumber(o.CritChance) or 0) / 100, stun = eventRate(o, "HeavyStun", hits),
		perfect = most and PERFECT * m_min(tonumber(o.Speed) or 0, most) or 0 }
end

local function averageCharges(env, f)
	local o, rates, more, spent, resonance, double = env.player.output, {}, {}, {}, false, 0
	local events, any = charging(env), 0
	events.infusion, events.broken = infusing, f.breaks
	-- once in 4 seconds, and then the next hit of the enemy has to be deflected. About one hit every 2 seconds
	local deflects = m_min(tonumber(o.DeflectChance) or 0, 100) / 100
	events.deflect = deflects > 0 and 1 / (4 + 2 / deflects) or 0
	local function gain(kind, rate) rates[kind] = (rates[kind] or 0) + rate end
	local function bySupports(group, does)
		local bonus = 1
		for _, extra in ipairs(supportsIn(group, MORE_CHARGES)) do bonus, any = bonus + extra[1], any + extra[2] end
		for _, way in ipairs(supportsIn(group, SUPPORT_WAYS)) do gain(way.kind, (does[way.event] or 0) * way.chance * bonus) end
	end
	bySupports(build.skillsTab.socketGroupList[1], events)
	if playerGroup and playerGroup.enabled then
		if not playerEnv then		-- what the player does beside the totems, needed only once
			local main = build.mainSocketGroup
			for i, group in ipairs(build.skillsTab.socketGroupList) do if group == playerGroup then build.mainSocketGroup = i end end
			playerEnv = calculate()
			build.mainSocketGroup = main
		end
		local does = charging(playerEnv)
		for event, rate in pairs(does) do events[event] = events[event] + rate end
		bySupports(playerGroup, does)
	end
	for _, way in ipairs(allChargeWays(env)) do
		if way.event == "resonance" then resonance = true
		elseif way.event == "double" then double = double + 1
		elseif way.event == "spend" then spent[way.kind] = true
		elseif way.event == "more" then more[way.kind] = (more[way.kind] or 0) + way.chance
		elseif events[way.event] and way.kind then gain(way.kind, events[way.event] * way.chance) end
	end
	for _, group in ipairs(build.skillsTab.socketGroupList) do
		local gem = group.enabled and leader(group)
		if gem and gem.name == "Combat Frenzy" then
			local wait = env.modDB:Sum("BASE", nil, "CombatFrenzyCooldown")
			gain("frenzy", m_min(f.freezes + f.electrocutes, 1 / m_max(wait, 1)))
		end
	end
	if env.player.mainSkill.activeEffect.grantedEffect.name == "Boneshatter" then gain("endurance", f.stuns) end
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		if i > 1 and supportsIn(group, { ["Guatelitzi's Ablation"] = true })[1] then gain("power", onSkeleton() / 4) end
	end
	for _, one in ipairs(f.beside) do
		if one.makes == "power" or one.makes == "frenzy" then
			gain(one.makes, 1 / one.every)
			for _, extra in ipairs(supportsIn(groupOf[one], MORE_CHARGES)) do gain(one.makes, extra[1] / one.every); any = any + extra[2] end
		end
	end
	if resonance then
		rates.power, rates.frenzy, rates.endurance = rates.frenzy, rates.endurance, rates.power
	end
	local found
	f.chargeRates = {}
	bonusOf[f.chargeRates] = {}
	any = any * ((rates.power or 0) + (rates.frenzy or 0) + (rates.endurance or 0)) / #CHARGES
	for _, kind in ipairs(CHARGES) do
		local rate = ((rates[kind:lower()] or 0) + any) * (1 + double + (more[kind:lower()] or 0))
		f.chargeRates[kind] = rate
		bonusOf[f.chargeRates][kind] = 1 + double + (more[kind:lower()] or 0)
		local lasts = tonumber(o[kind .. "ChargesDuration"]) or 15
		local spender = rate > 0 and (spent[kind:lower()] and "a passive or item" or spends(kind))
		if spender == "Barrage" then lasts = 3 elseif spender then lasts = 0 end		-- each volley takes all of them
		local count = m_min(math.floor(rate * lasts + 1e-6), tonumber(o[kind .. "ChargesMax"]) or 0)
		if count > 0 then found = found or {}; found[kind] = count end
	end
	return found
end

-- How much Rage there is on average. It comes with every melee hit, and 2 seconds after the last one
-- 10 are lost per second. Rage that regenerates is taken as if it kept the loss away, or the gem for
-- it would do nothing at all.
local function rageOf(env)
	local mods, cfg = env.modDB, env.player.mainSkill.skillCfg
	local most = mods:Sum("BASE", cfg, "MaximumRage") * calcLib.mod(mods, nil, "MaximumRage")
	local regenerates = m_max(mods:Sum("BASE", nil, "RageRegen"), tonumber(env.player.output.RageRegenRecovery) or 0)
	local perHit, ignites, hits, ignited = 0, 0, 0, 0
	for _, way in ipairs(allChargeWays(env)) do
		if way.event == "rageOnHit" then perHit = perHit + way.chance
		elseif way.event == "rageOnIgnite" then ignites = ignites + way.chance end
	end
	local gained, both = 0, { { env, build.skillsTab.socketGroupList[1] } }
	if playerGroup and playerGroup.enabled and playerEnv then t_insert(both, { playerEnv, playerGroup }) end
	for _, one in ipairs(both) do
		local o, skill = one[1].player.output, one[1].player.mainSkill
		if not skill.activeEffect.statSet.skillFlags.totem then
			local rate = hitsPerSecond(o)
			local often = m_min(rate, 2)		-- only one hit every half second can bring Rage
			if skill.skillTypes[SkillType.Melee] and skill.skillTypes[SkillType.Attack] and rate > 0 then
				local each = perHit
				for _, support in ipairs(supportsIn(one[2], RAGE_SUPPORTS)) do each = each + (support.gain or support.part * most) end
				if each > 0 then hits, gained = hits + often, gained + each * often end
			end
			local lit = ignites > 0 and rate * m_min(tonumber(o.IgniteChancePerHit) or tonumber(o.IgniteChance) or 0, 100) / 100 or 0
			if lit > 0 then hits, gained = hits + lit, gained + ignites * lit end
		end
	end
	if most <= 0 or gained + regenerates <= 0 then return 0 end
	local price = supportsIn(build.skillsTab.socketGroupList[1], RAGEFORGED)[1]
	if price then
		local o = env.player.output
		local spent = price * (tonumber(o.Speed) or 0) / (env.player.mainSkill.skillData.averageBurstHits or 1)
		if spent > gained + regenerates then return 10, (gained + regenerates) / spent end		-- only just enough, and only sometimes
	end
	if regenerates > 0 or mods:Flag(nil, "InherentRageLossIsPrevented") then return most end
	-- The game's own constants, 5 a second after 4 seconds. PoB still has 10 after 2.
	local pause, delay = 1 / hits, d.gameConstants["BaseRageLossDelayMs"] / 1000 + mods:Sum("BASE", nil, "InherentRageLossDelay")
	local lost, each = d.gameConstants["BaseRageLossPerMinute"] / 60 * calcLib.mod(mods, nil, "InherentRageLoss") * m_max(pause - delay, 0), gained / hits
	return math.floor(each > lost and most - lost / 2 or m_min(each, most) / 2)
end

-- Trinity counts how attuned somebody is to each element. A hit adds 13 to the element that did most and takes
-- 3 from the others, so an element fills up to 100 if it is the strongest one in 3 of 16 hits.
local SPREAD = { Fire = { 0.7, 1.3 }, Cold = { 0.8, 1.2 }, Lightning = { 0.1, 1.9 } }		-- of the average, usual rolls
local function resonance(env)
	local o, points, strongest = env.player.output, 12, { Fire = 0, Cold = 0, Lightning = 0 }
	local hand = tonumber(o.FireHitAverage) and o or o.MainHand or o
	local function rolls(kind)
		local all, average = {}, tonumber(hand[kind .. "HitAverage"]) or 0
		for i = 1, points do all[i] = average * (SPREAD[kind][1] + (SPREAD[kind][2] - SPREAD[kind][1]) * (i - 0.5) / points) end
		return all
	end
	local fire, cold, lightning = rolls("Fire"), rolls("Cold"), rolls("Lightning")
	for _, f in ipairs(fire) do for _, c in ipairs(cold) do for _, l in ipairs(lightning) do
		local most = m_max(f, c, l)
		if most > 0 then
			local kind = most == f and "Fire" or most == c and "Cold" or "Lightning"
			strongest[kind] = strongest[kind] + 1 / points ^ 3
		end
	end end end
	local count = 0
	for _, share in pairs(strongest) do if share > 3 / 16 then count = count + 100 end end
	return hitsPerSecond(o) > 0 and count or 0
end

-- Granted skills have no gem, only an effect.
local function groupName(group)
	local gem = leadingGem(group)
	return gem and (gem.gemData and gem.gemData.name or gem.grantedEffect and gem.grantedEffect.name) or ""
end

-- These count with full strength for a part of the time, see PARTIAL. In a breach a flame appears every
-- 1.2 seconds, one in three is purple and works for 8 seconds: two at a time.
local FULL = {
	["Sigil of Power"] = { ["Multiplier:SigilOfPowerStage"] = 4 },
	["Scavenged Plating"] = { ["Multiplier:ScavengedPlatingStacks"] = 10 },
	["Into the Breach"] = { ["Multiplier:PurpleFlamesCount"] = 2 },
}

-- Every second in Demon Form adds a flame that burns life, up to 10. A player goes back when half of the
-- life is gone, and has to wait 15 seconds before the next time.
local function demonForm(env)
	local o, skill = env.player.output, env.player.mainSkill
	local life, regenerates = tonumber(o.Life) or 0, tonumber(o.LifeRegenRecovery) or 0
	if life < 100 or not skill.skillTypes[SkillType.Spell] or skill.minion then return end
	local lost, flames, seconds, most = 0, 0, 0, 10
	for _, node in pairs(env.allocNodes) do
		if node.ascendancyName and node.sd and node.sd[1] == "Demonflame has no maximum" then most = math.huge end
	end
	while seconds < 60 do
		local now = m_min(seconds + 1, most)
		lost = m_max(lost + now * DEMONFLAME - regenerates, 0)
		if lost > life / 2 then break end
		seconds, flames = seconds + 1, flames + now
	end
	if seconds < 1 then return end
	local pause = 16 / calcLib.mod(env.modDB, nil, "CooldownRecovery")
	return { flames = math.floor(flames / seconds + 0.5), every = seconds + pause, share = seconds >= 60 and 1 or seconds / (seconds + pause) }
end

-- How often the enemy is Withered at the same time, 10 at most. Every one makes damage over time 5 % stronger.
local FIGHT = 30		-- seconds, the same as for flasks
local function withered(env)
	local o, main = env.player.output, env.player.mainSkill
	local stacks, rate, forever = 0, 0, false
	local function add(perSecond, seconds) stacks, rate = stacks + perSecond * seconds, rate + perSecond end
	for _, other in ipairs(env.player.activeSkillList) do
		local effect = other.activeEffect
		if effect.grantedEffect.id:find("WitheringPresencePlayer$") and not effect.statSet.skillFlags.disable
				and not (other.socketGroup and not other.socketGroup.enabled) then
			local level = effect.grantedEffect.statSets[1].levels[effect.level]
			add(1000 / m_max(level and level[1] or 1800, 100), calcSkillDuration(other.skillModList, other.skillCfg, other.skillData, env, env.enemyDB))
		end
	end
	local hits = hitsPerSecond(o)
	if hits > 0 and not main.minion then
		for _, way in ipairs(allChargeWays(env)) do
			if way.event == "wither" and (not way.spell or main.skillTypes[SkillType.Spell]) then add(hits * m_min(way.chance, 1), way.lasts) end
		end
		for _, gem in ipairs(build.skillsTab.socketGroupList[1].gemList) do
			if gem.enabled and gem.gemData and gem.gemData.name == "Withering Touch" then
				local hand = o.MainHand or o
				local chance = 1.75 * (tonumber(o.ChaosHitAverage or hand.ChaosHitAverage) or 0) / m_max(tonumber(o.EnemyAilmentThreshold) or 1, 1)
				add(hits * chance, 4)
			end
		end
	end
	if rate <= 0 then return 0 end
	for _, way in ipairs(allChargeWays(env)) do
		-- "does not expire on enemies ignited by you" needs an ignite that never ends
		if way.event == "witherStays" then
			local burning = hits * m_min(m_max(tonumber(o.IgniteChancePerHit) or 0, tonumber(o.IgniteChance) or 0) / 100, 1) * (tonumber(o.IgniteDuration) or 0)
			forever = forever or not way.ignited or burning >= 1
		end
	end
	if forever then
		local full = 10 / rate		-- seconds until there are ten
		stacks = full < FIGHT and 10 * (1 - full / FIGHT / 2) or rate * FIGHT / 2
	end
	return m_min(math.floor(stacks + 0.5), 10)
end

-- What the hits of the main skill cause so often that it is almost always there, at least 95 % of the time. PoB only
-- counts it if somebody ticks a box. All other passives and supports for it do nothing in here.
local CAUSED = { Ignited = "Ignite", Chilled = "Chill", Shocked = "Shock", Poisoned = "Poison", Bleeding = "Bleed" }
local ON_ME = { CritRecently = true, SkillCritRecently = true, CritInPast8Sec = true }
local SURE = 0.95
local askedCache = setmetatable({}, { __mode = "k" })
local function asksFor(modList, keep)		-- which of these conditions do these modifiers ask for?
	local known = modList and askedCache[modList]
	if known or not modList then return known end
	known = false
	for _, mod in ipairs(modList) do
		for _, tag in ipairs(mod) do
			if tag.type == "Condition" or tag.type == "ActorCondition" and tag.actor == "enemy" then
				for _, name in ipairs(tag.varList or { tag.var }) do
					if CAUSED[name] or ON_ME[name] or name == "Burning" then
						known = known or {}
						known[tag.neg and "no " .. name or name] = true
					end
				end
			end
		end
	end
	if keep then askedCache[modList] = known end
	return known
end
local function caused(env, found)
	local o, main = env.player.output, env.player.mainSkill
	local hits = main.minion and 0 or hitsPerSecond(o)
	if hits <= 0 then return false end
	local hand, any, asked = o.MainHand or o, false, {}
	local function ask(modList, keep) for name in pairs(asksFor(modList, keep) or {}) do asked[name] = true end end
	for _, node in pairs(env.allocNodes) do ask(node.modList, true) end
	for _, item in pairs(env.player.itemList) do ask(item.modList or item.baseModList, true) end
	for _, skill in ipairs(env.player.activeSkillList) do ask(skill.skillModList) end
	local crits = hits * (tonumber(o.CritChance or hand.CritChance) or 0) / 100
	for name in pairs(ON_ME) do
		if (asked[name] or asked["no " .. name]) and 1 - math.exp(-crits * (name == "CritInPast8Sec" and 8 or RECENTLY)) >= SURE then found["Condition:" .. name], any = true, true end
	end
	for condition, name in pairs(CAUSED) do
		local chance = m_min(m_max(tonumber(o[name .. "ChancePerHit"]) or 0, tonumber(o[name .. "Chance"]) or 0, tonumber(o[name .. "ChanceOnHit"] or hand[name .. "ChanceOnHit"]) or 0) / 100, 1)
		local tries = hits * (tonumber(o[name .. "Duration"]) or 0)
		-- "against enemies that are not poisoned" ends itself as soon as it works
		if chance > 0 and not asked["no " .. condition] and tries >= 1 and 1 - (1 - chance) ^ tries >= SURE and (condition == "Shocked" or asked[condition] or condition == "Ignited" and asked.Burning) then
			found["enemy Condition:" .. condition], any = true, true
			if condition == "Ignited" then found["enemy Condition:Burning"] = true end
			if condition == "Shocked" then		-- it also makes all damage stronger
				local shock = data.nonDamagingAilment.Shock
				found["enemy Condition:ShockedConfig"] = true
				found["enemy ShockVal"] = m_min(math.floor(shock.default * (tonumber(o.ShockEffectMod or hand.ShockEffectMod) or 1)), tonumber(o.MaximumShock) or shock.max)
			end
		end
	end
	return any
end

-- Supports that expose the enemy for 8 seconds each time the main skill ignites, shocks or freezes it. How much of the
-- time that is lowers the strength, a bit too cautious for a build that has it half of the time.
local EXPOSES = { ["Fire Exposure"] = "Ignite", ["Lightning Exposure"] = "Shock", ["Cold Exposure"] = "Freeze" }
local function exposed(env)
	local o, share = env.player.output, 0
	local hits = env.player.mainSkill.minion and 0 or hitsPerSecond(o)
	for _, ailment in ipairs(supportsIn(build.skillsTab.socketGroupList[1], EXPOSES)) do
		local rate = ailment == "Freeze" and eventRate(o, "Freeze", hits)
			or hits * m_min(m_max(tonumber(o[ailment .. "ChancePerHit"]) or 0, tonumber(o[ailment .. "Chance"]) or 0) / 100, 1)
		share = m_max(share, m_min(rate * 8, 1))
	end
	return math.floor(30 * share)
end

-- Buffs that depend on what the character does all the time.
local function statesOf(env)
	local found, any = {}, false
	any = caused(env, found)
	-- Infernal Step gets one flame more with every use, up to three.
	if env.player.mainSkill.activeEffect.grantedEffect.name == "Infernal Step" then found["Multiplier:SacrificialFlame"], any = 3, true end
	local exposure = exposed(env)
	if exposure > 0 then
		for _, kind in ipairs({ "Fire", "Cold", "Lightning" }) do found["enemy " .. kind .. "Exposure"] = exposure end
		any = true
	end
	local decay = withered(env)
	if decay > 0 then found["enemy Multiplier:WitheredStack"], any = decay, true end
	local rage, forged = rageOf(env)
	if rage > 0 then found["Multiplier:RageStack"], any = rage, true end
	forgedShare = forged
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		local gem = i > 1 and group.enabled and { name = groupName(group) }
		if gem and gem.name == "Trinity" then
			found["Multiplier:ResonanceCount"], any = resonance(env), true
		elseif gem and gem.name == "Demon Form" then
			demon = demonForm(env)
			if demon then found["Condition:DemonForm"], found["Multiplier:DemonFlameStacks"], any = true, demon.flames, true end
		elseif gem and FULL[gem.name] then
			for name, value in pairs(FULL[gem.name]) do found[name] = value end
			any = true
		elseif gem and gem.name == "Jagged Edge" then		-- a shard for each impale that a hit pulls out, for 8 seconds
			local o = env.player.output
			local pulled = hitsPerSecond(o) * m_min((tonumber(o.ImpaleChance) or 0) / 100, 1)
			found["Multiplier:JaggedEdgeShards"], any = math.floor(pulled * 8), true
		elseif gem and BANNERS[gem.name] then
			found["Condition:BannerPlanted"], found["Condition:UsedGlorySkillInPast20Sec"], any = true, true, true
		end
	end
	any = bf_ascended(env, plainFacts, found, hitsPerSecond(env.player.output)) or any		-- see ascended.lua
	return any and found or nil
end

-- Charged Staff takes all Power Charges at once, the more the better, and holds them for some seconds each.
local function fillStaff(env, rate)
	for _, other in ipairs(env.player.activeSkillList) do
		local flags = other.activeEffect.statSet.skillFlags
		if other.activeEffect.grantedEffect.id == "ChargedStaffPlayer" and other.socketGroup and other.socketGroup.enabled and not flags.disable then
			rate = rate * perCharge(other.socketGroup)
			local each = 6 * calcLib.mod(other.skillModList, other.skillCfg, "Duration", "PrimaryDuration")
			local count = m_max(1, m_min(math.floor(rate * (tonumber(env.player.output.PowerChargesDuration) or 15)), tonumber(env.player.output.PowerChargesMax) or 0))
			if rate > 0 then return { charges = count, every = count / rate, share = m_min(1, rate * each) } end
		end
	end
end

local certain		-- charges that are given, see chargedFacts
local likely = false		-- did the last build need a second calculation? Only saves time, the result is the same
local function withCharges()
	charges, staff, states, demon = certain or {}, nil, {}, nil
	local result
	local function tell(more)		-- for the guide and the import code
		if more.ascended then
			result.ascended = list()
			for _, rule in ipairs(more.ascended) do t_insert(result.ascended, { from = rule.from, says = rule.says, text = rule.text }) end
			more.ascended = nil
		end
		result.states = more
	end
	if likely then
		lastEnv = calculate(nil, true)
		plainFacts = facts(lastEnv)
	else
		result = cautiousFacts()
	end
	if certain then
		local more = statesOf(lastEnv) or {}
		states = more
		if next(states) or not result then result = cautiousFacts() end
		charges, states, result.charges, result.chargeRates, result.demonShare, demon = {}, {}, certain, {}, demon and demon.share, nil
		tell(more)
		return result
	end
	local hopeful = tonumber(lastEnv.player.output.TotalDPS) or 0
	local found, more = averageCharges(lastEnv, plainFacts), statesOf(lastEnv)
	local rates = plainFacts.chargeRates
	staff = fillStaff(lastEnv, rates.Power)
	likely = found or staff or more
	if likely then
		local share, forged = staff and staff.share, forgedShare
		charges, states = found or {}, more or {}
		result = cautiousFacts()
		if forged then		-- the others have less than it takes
			local enough = result
			states["Multiplier:RageStack"] = 5
			result = mix(enough, cautiousFacts(), forged)
			states["Multiplier:RageStack"] = 10
		end
		charges, staff, states, result.chargeRates, result.staff = {}, nil, {}, rates, share
		if more then tell(more) end
		result.demonShare, demon = demon and demon.share, nil
		result.hopefulHit = hopeful		-- what PoB shows by itself, before Rage and the like
	else
		result = result or cautiousFacts()
		result.chargeRates = rates
	end
	result.charges = found or {}
	return result
end

local wantsDemon = false		-- is Demon Form worth half of the life? Only a run with effective HP can tell
local function realFacts()
	local groups, partial = build.skillsTab.socketGroupList, {}
	for i, group in ipairs(groups) do
		local name = i > 1 and group.enabled and groupName(group) or nil
		local rule = PARTIAL[name or ""]
		if rule == false then group.enabled = false; t_insert(partial, { group = group })
		elseif rule then t_insert(partial, { group = group, rule = rule, name = name }) end
	end
	-- The order in which a player has them must not matter.
	table.sort(partial, function(a, b) return (a.name or "") < (b.name or "") end)
	local result = withCharges()
	local env, from = lastEnv, snapshot(result)
	for _, helper in ipairs(partial) do
		if helper.name == "Demon Form" then
			-- Half of the life is gone at the end of it. Is that worth it?
			local function worth(f)
				return damageOf(f) * math.sqrt(f.ehp) * (1 - f.busy)
			end
			helper.share = m_max(helper.rule(result), 0)
			helper.group.enabled = false
			local without = withCharges()
			helper.group.enabled = true
			local old, mixed = worth(without), mix(result, without, helper.share, from)
			mixed.ehp, mixed.maxHits = without.ehp * (1 - 0.5 * without.life / m_max(without.life + without.energyShield, 1)), without.maxHits
			mixed.spirit, mixed.spiritUsed, mixed.missingAttributes = without.spirit, without.spiritUsed, without.missingAttributes
			if not damageOnly then wantsDemon = helper.share > 0 and worth(mixed) > old end
			result = mixed
			if helper.share <= 0 or not wantsDemon then
				helper.share, helper.group.enabled = 0, false
				result = withCharges()
				from = snapshot(result)
			end
		end
	end
	local function reduce(helper, share)
		helper.group.enabled = false
		local whole, without = result, withCharges()
		local now = snapshot(without)
		helper.share, helper.lasting = share, share + (1 - share) * (from.damage > 0 and now.damage / from.damage or 0)
		result = mix(whole, without, share, from)
		for _, key in ipairs({ "spirit", "spiritUsed", "curses", "marks", "missingAttributes" }) do result[key] = whole[key] end
		-- What cannot help at all stays off, or the next one would be measured with it.
		if share > 0 then helper.group.enabled = true else from = now end
	end
	local function useless()
		for _, helper in ipairs(partial) do
			if helper.rule and not helper.share and helper.rule(result) <= 0 then return helper end
		end
	end
	local none = useless()
	while none do reduce(none, 0); none = useless() end
	local shares, used = {}, list()
	for _, helper in ipairs(partial) do shares[helper] = helper.rule and not helper.share and helper.rule(result) or nil end
	for _, helper in ipairs(partial) do
		local share = shares[helper]
		if share and share < 1 then reduce(helper, share) end
		if helper.rule then t_insert(used, { name = helper.name, share = helper.share or share, lasting = helper.lasting }) end
	end
	for _, helper in ipairs(partial) do helper.group.enabled = true end
	-- With its armour broken the enemy takes more physical damage.
	local share = m_min(1, BROKEN * (result.breaks or 0))
	if share > 0.02 and not brokenArmour then
		local breaks, whole = result.breaks, result
		local before = damageOnly
		brokenArmour, damageOnly = true, true
		result = mix(realFacts(), whole, share)
		brokenArmour, damageOnly = false, before
		for _, key in ipairs({ "spirit", "spiritUsed", "curses", "marks", "missingAttributes", "charges", "chargeRates", "beside", "busy", "manaCost", "wardCost", "speed", "problems" }) do result[key] = whole[key] end
		result.breaks, result.broken = breaks, share
	end
	lastEnv = env
	result.helpers = used
	return result
end

-- Some spells are much stronger with an elemental infusion. PoB knows the stronger version as a
-- part (part), as one that comes on top (also) or as a setting (flag).
local INFUSED = {
	Comet = { { "fire", part = "Fire-Infused" } }, ["Ball Lightning"] = { { "fire", part = "Fire-Infused" } },
	Spark = { { "cold", part = "Cold-Infused" } }, ["Ice Nova"] = { { "cold", part = "Cold-Infused" } },
	Arc = { { "lightning", flag = "Condition:ArcLightningInfused" } },
	["Frost Darts"] = { { "cold", also = "Explosion" } }, ["Ember Fusillade"] = { { "lightning", also = "Beam" } },
	Firestorm = { { "cold", also = "Ice Bolts" }, { "lightning", also = "Lightning Bolts" } },
}
-- The number of the part that is only the skill with an infusion.
function infusedPart(gem)
	for _, rule in ipairs(gem.gemData and INFUSED[gem.gemData.name] or {}) do
		for i, set in ipairs(rule.part and gem.gemData.grantedEffect.statSets or {}) do
			if set.label == rule.part then return i end
		end
	end
end
-- Whoever chose that part in PoB still has to find the infusions, we count how often that works.
function withoutInfusion(gem)
	local part = infusedPart(gem)
	local id = part and gem.gemData.grantedEffectId
	if part and gem.statSet and gem.statSet[id] == part then gem.statSet[id] = 1 end
end
local TURNED = { cold = "fire", fire = "lightning", lightning = "cold" }		-- by Elemental Equilibrium
-- How many infusions of each kind come per second, and how often one stays although it was used.
local function infusions(env, f)
	local have, keep, more, other = { cold = 0, fire = 0, lightning = 0, any = 0 }, 0, 0, false
	for _, way in ipairs(allChargeWays(env)) do
		if way.event == "infusionKeep" then keep = keep + way.chance
		elseif way.event == "infusionMore" then more = more + way.chance
		elseif way.event == "infusionOther" then other = true end
	end
	local turn = false
	for _, node in pairs(env.allocNodes) do turn = turn or node.dn == "Elemental Equilibrium" end
	for _, one in ipairs(f.beside) do
		local kind, rate = turn and TURNED[one.makes] or one.makes, (1 + more) / one.every
		if have[kind] then have[kind] = have[kind] + rate end
		if other and TURNED[kind] then		-- one more of another kind, by chance one of the other two
			for another in pairs(TURNED) do if another ~= kind then have[another] = have[another] + rate / 2 end end
		end
	end
	return have, m_min(keep, 0.9)
end

-- An infusion lies on the ground, under the boss, and somebody has to walk there and back to a
-- safe place. A character can carry three of them, for 20 seconds.
local WALK, CARRIED = 2, 3		-- seconds, estimated

local plainPace		-- does the chosen part of the skill only have an average? See ownPace
local function infusedFacts()
	local first = realFacts()
	if plainPace == nil then plainPace = first.onlyAverage end
	local gem = leadingGem(build.skillsTab.socketGroupList[1])
	local rules = first.beside[1] and gem and gem.gemData and INFUSED[gem.gemData.name]
	local env, uses = lastEnv, (first.speed or 0) * (1 - first.busy)
	if not rules or uses <= 0 or env.player.mainSkill.activeEffect.statSet.skillFlags.totem then return first end
	local have, keep = infusions(env, first)
	local plan, best, collected = {}, 0, 0
	for _, rule in ipairs(rules) do
		local need = uses
		for _, source in ipairs(first.sources) do		-- one storm needs one, however often it is cast again
			if source.lasting and (source.duration or 0) > 0 then need = m_min(need, 1 / source.duration) end
		end
		local share = m_min(1, (have[rule[1]] + have.any) / (1 - keep) / need)
		if share > 0 then
			collected = collected + m_min(have[rule[1]], share * need * (1 - keep))		-- per second
			have.any = have.any - m_max(share * need * (1 - keep) - have[rule[1]], 0)
			infusing, best = infusing + share * need, m_max(best, share)
			t_insert(plan, { rule = rule, share = share })
		end
	end
	if not plan[1] then return first end
	for _, way in ipairs(allChargeWays(env)) do
		if way.event == "infusion" or way.event == "infusionRecent" then
			local after, share = realFacts(), m_min(1, infusing * RECENTLY)
			local kept, rates = after.charges, after.chargeRates
			env = lastEnv
			first = share < 1 and mix(after, first, share) or after
			first.charges, first.chargeRates = kept, rates
			break
		end
	end
	local id, old = gem.gemData.grantedEffectId, gem.statSet
	local chosen, number, result = old and old[id] or 1, {}, first
	for i, set in ipairs(gem.gemData.grantedEffect.statSets) do number[set.label] = i end
	for _, one in ipairs(plan) do
		local rule, share = one.rule, one.share
		local part = number[rule.part or rule.also]
		if rule.flag or part and part ~= chosen then
			if rule.flag then infusedFlag = rule.flag else gem.statSet = { [id] = part } end
			local before = damageOnly
			damageOnly = true
			local strong = realFacts()
			gem.statSet, infusedFlag, damageOnly = old, nil, before
			if rule.also then
				for _, source in ipairs(strong.sources) do
					if source.lasting then source.interval = m_max(source.interval or 0, source.duration or 0) / share
					elseif source.hits then source.hits = source.hits * share
					else source.dps = source.dps * share end
					source.part, source.named = part, true
					local same
					for i, other in ipairs(result.sources) do
						if source.kind == "ailment" and other.name == source.name then		-- only the stronger one counts
							same = true
							if source.dps > other.dps then result.sources[i] = source end
						end
					end
					if source.kind ~= "ailment" then source.name = rule.also .. ": " .. source.name end
					if not same then t_insert(result.sources, source) end
				end
			else
				result = mix(strong, first, share)
				for _, key in ipairs({ "manaCost", "wardCost", "speed", "helpers", "charges", "chargeRates", "beside", "busy", "problems" }) do result[key] = first[key] end
			end
		end
	end
	lastEnv, result.infused = env, best
	local slower = 1 / (1 + collected * WALK / CARRIED)
	result.busy, result.manaCost, result.walking = 1 - (1 - result.busy) * slower, result.manaCost * slower, 1 - slower
	result.wardCost = result.wardCost * slower
	return result
end

-- A skill can hit the same enemy with several of its parts. PoB calculates one at a time.
-- blend.parts: number of the part -> how often it comes per use, or in a row of uses
-- (blend.turn), like the third strike of three.
local function blendedFacts(blend)
	infusing = 0
	local first = infusedFacts()
	local main = build.skillsTab.socketGroupList[1]
	local gem = blend and leadingGem(main)
	if not (gem and gem.gemData) then infusing = 0; return first end
	local id = gem.gemData.grantedEffectId
	local sets, chosen = gem.gemData.grantedEffect.statSets, gem.statSet and gem.statSet[id] or 1
	if not blend.parts[chosen] then infusing = 0; return first end
	local env, old, all, total = lastEnv, gem.statSet, { { f = first, part = chosen } }, 0
	for part = 1, #sets do
		if blend.parts[part] and part ~= chosen then
			gem.statSet = { [id] = part }
			local before = damageOnly
			damageOnly = true
			t_insert(all, { f = realFacts(), part = part })
			damageOnly = before
		end
	end
	gem.statSet, lastEnv, infusing = old, env, 0
	local uses, count, mana, life, ward = 0, 0, 0, 0, 0
	for _, one in ipairs(all) do
		one.weight = blend.parts[one.part]
		if blend.turn then
			local time = one.weight / m_max(one.f.speed, 0.01)
			count, total, one.weight = count + one.weight, total + time, time
		end
	end
	local sources, strongest = list(), {}
	for _, one in ipairs(all) do
		if blend.turn then one.weight = one.weight / total end
		mana, life, ward = mana + one.weight * one.f.manaCost, life + one.weight * one.f.lifeCost, ward + one.weight * one.f.wardCost
		for _, source in ipairs(one.f.sources) do
			source.part = source.part or one.part
			if source.kind == "ailment" then
				-- the enemy suffers from the strongest one only
				if source.hits then source.hits = source.hits * one.weight end
				local other = strongest[source.name]
				if not other then
					strongest[source.name] = source
					t_insert(sources, source)
				elseif source.dps > other.dps then
					for i, known in ipairs(sources) do if known == other then sources[i] = source end end
					strongest[source.name] = source
				end
			else
				source.dps = source.dps * one.weight
				if not source.named then source.name = sets[one.part].label .. ": " .. source.name end
				t_insert(sources, source)
			end
		end
	end
	first.sources = sources
	if blend.turn then first.manaCost, first.lifeCost, first.wardCost, first.speed = mana, life, ward, count / total end
	return first
end

-- Skills that spend a charge for something stronger, if there is one. PoB knows what it
-- does, but not how often there is a charge: only as often as the build makes them.
-- also: these parts come on top. instead: these come in place of all others.
-- holds: seconds one charge lasts while the skill is channelled.
local CHARGED = {
	["Rain of Arrows"] = { "Frenzy" }, ["Spiral Volley"] = { "Frenzy" },
	["Explosive Spear"] = { "Frenzy", also = { "Frenzy-Charged" } },		-- PoB knows only the burning ground of it
	["Storm Lance"] = { "Frenzy", instead = { "Projectile", "Frenzy-Charged", "Detonation" } },
	["Glacial Lance"] = { "Frenzy", also = { "Explosion" } },
	["Bloodied Blade"] = { "Frenzy", also = { "Explosion" } },
	["Gladiator's Prowess"] = { "Frenzy", also = { "Explosion", "Sand Disks" } },
	["Sand Scour"] = { "Frenzy", also = { "Sand Disks" } },
	["Flicker Strike"] = { "Power" },
	["Falling Thunder"] = { "Power", also = { "Projectile" } },
	["Spear Throw"] = { "Frenzy", also = { "Explosion" } },
	["Oil Barrage"] = { "Power", instead = { "Empowered" }, holds = 1.5 },
}
-- These cannot be used at all without one, and take all there are. Every charge is three strikes of Eviscerate,
-- each stronger than the one before.
local TAKES_ALL, PER_CHARGE = { Eviscerate = "Frenzy" }, 3
local function chargedFacts(blend)
	local first = blendedFacts(blend)
	-- One charge for every parry, with the support Frenzied Riposte in another attack. Nobody needs a special weapon
	-- for the skill itself, the second weapon set is free for one that can parry.
	first.earned, first.parries = 1 / PARRY.every, canParry()
	local gem = leadingGem(build.skillsTab.socketGroupList[1])
	local kind = gem and gem.gemData and TAKES_ALL[gem.gemData.name]
	if kind and first.chargeRates then
		local env, most = lastEnv, tonumber(lastEnv.player.output[kind .. "ChargesMax"]) or 0
		local lasts, rate = tonumber(lastEnv.player.output[kind .. "ChargesDuration"]) or 15, m_max(first.earned, first.chargeRates[kind])
		-- Engage brings several at once, and all that are more than somebody can have are lost.
		local each = 0
		for _, one in ipairs(first.beside) do
			if one.makes == kind:lower() and one.name == "Engage" then
				each = PARRY.every / one.every
				for _, extra in ipairs(supportsIn(groupOf[one], MORE_CHARGES)) do each = each * (1 + extra[1]) end
				each = each * ((bonusOf[first.chargeRates] or {})[kind] or 1)
			end
		end
		rate = m_max(first.earned, rate - m_max(each - most, 0) / PARRY.every)
		local kept = perCharge(build.skillsTab.socketGroupList[1])
			* (1 + env.modDB:Sum("BASE", nil, "Multiplier:Consumed" .. kind .. "ChargeEffect") / 100)		-- Thrilling Chase: some charges count twice
		mostHits = PER_CHARGE * rate * kept
		local function with(count)
			certain = {}
			for other, number in pairs(first.charges) do certain[other] = number end
			certain[kind] = count
			local f, hits, burning = blendedFacts(blend), 0, 0
			f.burst = PER_CHARGE * count * kept
			f.spread = (f.burst - 1) / m_max(f.speed, 0.01)
			for _, source in ipairs(f.sources) do
				if source.kind == "ailment" then burning = burning + source.dps * m_min((source.duration + f.spread) * rate / count, 1)
				elseif not source.minion then hits = hits + source.dps * m_min(mostHits / m_max(f.speed, 0.01), 1) end
			end
			return f, hits + burning, burning
		end
		-- All charges together are stronger. But bleeding stays longer on the enemy with one after the other.
		local least = m_max(1, m_min(math.floor(each), most))
		local count = m_max(least, m_min(math.floor(rate * lasts), most))
		local strong, worth, burning = with(count)
		if count > least and burning > 0.05 * worth then
			local often, more = with(least)
			if more > worth then strong = often end
		end
		certain, lastEnv, mostHits = nil, env, nil
		for _, key in ipairs({ "helpers", "charges", "chargeRates", "beside", "busy" }) do strong[key] = first[key] end
		strong.paid = rate
		strong.kept, strong.earned, strong.parries = kept, first.earned, first.parries
		return strong
	end
	local rule = gem and gem.gemData and CHARGED[gem.gemData.name]
	local rate = rule and first.chargeRates and first.chargeRates[rule[1]] or 0
	rate = rate * perCharge(build.skillsTab.socketGroupList[1])
	local uses = (first.speed or 0) * (1 - (first.busy or 0))
	if rate <= 0 or uses <= 0 or #first.problems > 0 then return first end
	local id, env, old = gem.gemData.grantedEffectId, lastEnv, gem.statSet
	local sets, chosen = gem.gemData.grantedEffect.statSets, old and old[id] or 1
	local number, parts, leads = {}, {}, chosen
	for i, set in ipairs(sets) do number[set.label] = i end
	if rule.instead then
		leads = number[rule.instead[1]]
		gem.statSet = { [id] = leads }
		for _, label in ipairs(rule.instead) do parts[number[label]] = 1 end
	elseif rule.also then
		for part, times in pairs(blend and blend.parts or { [chosen] = 1 }) do parts[part] = times end
		for _, label in ipairs(rule.also) do parts[number[label]] = 1 end
	end
	local need = rule.holds and 1 / rule.holds or uses
	local most = tonumber(env.player.output[rule[1] .. "ChargesMax"]) or 0
	certain = {}
	for kind, count in pairs(first.charges) do certain[kind] = count end
	certain[rule[1]] = m_max(1, m_min(math.floor(rate / need), most))
	damageOnly = true
	local strong = blendedFacts(next(parts) and { parts = parts } or nil)
	certain, gem.statSet, lastEnv, damageOnly = nil, old, env, false
	if #strong.problems > 0 then return first end
	for _, one in ipairs({ { first, chosen }, { strong, leads } }) do
		for _, source in ipairs(one[1].sources) do		-- so that the same names mean the same
			source.part = source.part or one[2]
			if #sets > 1 and source.kind ~= "ailment" and not source.name:find(": ", 1, true) then
				source.name = sets[one[2]].label .. ": " .. source.name
			end
		end
	end
	local share, known = m_min(1, rate / need), {}
	for _, source in ipairs(first.sources) do known[source.name] = true end
	for _, source in ipairs(strong.sources) do
		if source.lasting and not known[source.name] then		-- comes less often, but stays as strong
			source.dps, source.interval = source.dps / share, (source.interval or 1 / uses) / share
		end
	end
	local result = mix(strong, first, share)
	for _, key in ipairs({ "helpers", "charges", "chargeRates", "beside", "busy", "problems" }) do result[key] = first[key] end
	result.charged = share
	return result
end

-- Totems that cost charges. more and longer: what one Power or Endurance Charge adds for this totem.
-- idle: how long each warrior stands around, as part of the time it needs for its strike.
-- A build that makes no charges at all counts as if it made one a minute. That is worth almost
-- nothing, but the search sees which way is up.
local CHARGE_TOTEMS = {
	["Spell Totem"] = { needs = 3, kinds = { "Power", "Endurance" }, more = 0.2, longer = 0.2, idle = 0 },
	["Ancestral Warrior Totem"] = { needs = 3, kinds = { "Endurance" }, more = 0, longer = 0, idle = 0.5 },
}
local ALMOST_NONE = 1 / 60

-- The main skill is used by totems. PoB calculates what one of them does and never asks
-- how long it stands, so count those that a player can keep up, and what raising them costs.
local function totemFacts(blend)
	plainPace = nil
	local result = chargedFacts(blend)
	-- An infusion, a charge or a further strike comes with the use of the skill, so it has the same pace.
	for _, source in ipairs(result.sources) do if not source.minion then source.average = plainPace end end
	result.onlyAverage = plainPace
	local group = build.skillsTab.socketGroupList[1]
	local totem
	for _, gem in ipairs(group.gemList) do
		local effect = gem.gemData and gem.gemData.grantedEffect
		if effect and not effect.support and gem.enabled and effect.skillTypes[SkillType.SummonsTotem] then totem = effect end
	end
	if not totem or (group.mainActiveSkill or 1) == 1 then return result end
	local env, chosen = lastEnv, group.mainActiveSkill
	group.mainActiveSkill = 1
	local raising = calculate().player.output
	group.mainActiveSkill, lastEnv = chosen, env
	local limit, place = tonumber(raising.ActiveTotemLimit) or 0, tonumber(raising.TotemPlacementTime) or 1
	local lasts = tonumber(raising.TotemDuration) or tonumber(raising.Duration) or 0
	local count, paid = m_min(limit, lasts / place), nil
	local rule = CHARGE_TOTEMS[totem.name]
	if rule then
		local rates, all = {}, 0
		for _, kind in ipairs(rule.kinds) do
			rates[kind] = result.chargeRates[kind] or 0
			all = all + rates[kind]
		end
		local power = all > 0 and (rates.Power or 0) / all or 0
		lasts = lasts * (1 + rule.longer * rule.needs * (all > 0 and 1 - power or 0))
		local each = m_max(all, ALMOST_NONE) * perCharge(group) / rule.needs		-- totems per second
		each = each * (1 - result.busy)
		count = m_min(limit, lasts * each / (1 + each * place))		-- raising them leaves less time for making charges
		for _, source in ipairs(result.sources) do
			source.dps = source.dps * (1 + rule.more * rule.needs * power) / (source.kind == "ailment" and 1 or 1 + rule.idle)
			if source.hits then source.hits = source.hits / (1 + rule.idle) end
		end
		paid = all
	end
	result.busy, result.besideMana = 0, 0		-- a totem does not wait for the player
	result.totems = { count = count, limit = limit, lasts = lasts, place = place, name = totem.name, charges = paid }
	for _, source in ipairs(result.sources) do
		if source.hits then source.hits = source.hits * count
		elseif source.kind ~= "dot" then source.dps = source.dps * count end
	end
	result.manaCost = lasts > 0 and (tonumber(raising.ManaCost) or 0) * count / lasts or 0
	result.lifeCost = lasts > 0 and (tonumber(raising.LifeCost) or 0) * count / lasts or 0
	result.wardCost = lasts > 0 and (tonumber(raising.WardCost) or 0) * count / lasts or 0
	if playerEnv then		-- what the player does in the meantime
		local o, rest = playerEnv.player.output, lasts > 0 and m_max(1 - count * place / lasts, 0) or 1
		result.manaCost = result.manaCost + rest * ((tonumber(o.ManaPerSecondCost) or 0) + (tonumber(o.ManaPercentPerSecondCost) or 0) / 100 * result.mana)
		result.lifeCost = result.lifeCost + rest * ((tonumber(o.LifePerSecondCost) or 0) + (tonumber(o.LifePercentPerSecondCost) or 0) / 100 * result.life)
		local used = playerEnv.player.mainSkill.activeEffect
		result.meanwhile = { name = used.grantedEffect.name, damage = tonumber(o.TotalDPS) or 0, problem = (used.statSet.skillFlags.disable or playerEnv.player.mainSkill.disableReason) and true or false }
	end
	return result
end

-- As many minions as the Spirit that is left pays for, if the build does not say how many.
-- The other minions of the character, each kind measured as if it were the main skill. What
-- helps them only for a part of the time does as much for them as for those of the main skill,
-- which is right within a few percent and saves half of the work.
-- PoB adds up several skills in the same way: everything they share is only read once.
local function allyFacts(helpers)
	local groups, found, lasting = build.skillsTab.socketGroupList, list(), 1
	for _, helper in ipairs(helpers or {}) do lasting = lasting * (helper.lasting or 1) end
	local kept = { nodeAlloc = true, requirementsItems = true, requirementsGems = true, skills = true, everything = true }
	wipeGlobalCache()
	build.outputRevision = (build.outputRevision or 0) + 1
	local env, player, enemy, minion = calcs.initEnv(build, "CALCULATOR", {})
	for i, index in ipairs(allies) do
		if i > 1 then
			env = calcs.initEnv(build, "CALCULATOR", {}, { cachedPlayerDB = player, cachedEnemyDB = enemy, cachedMinionDB = minion,
				env = env, accelerate = kept })
		end
		build.mainSocketGroup = index
		env.player.mainSkill = nil
		for _, skill in ipairs(env.player.activeSkillList) do
			if skill.socketGroup == groups[index] and skill.minion then env.player.mainSkill = skill; break end
		end
		if env.player.mainSkill then
			prepareMinions(env)
			calcs.perform(env, true)
			local f, own = facts(env), list()
			for _, source in ipairs(f.sources) do
				if source.minion then
					source.dps = source.dps * lasting
					t_insert(own, source)
				end
			end
			t_insert(found, { sources = own, minions = f.minions, problem = f.problems[1] or "" })
		end
	end
	build.mainSocketGroup = 1
	return found
end

-- Skills that passives trigger and that deal damage on their own, see ascended.lua.
function BF_TRIGGERS(result)
	local groups, found, c = build.skillsTab.socketGroupList, list(), nil
	if playerEnv or lastEnv.player.mainSkill.skillTypes[SkillType.SummonsTotem] or lastEnv.player.mainSkill.minion then return found end
	local lasting = 1		-- what helps only for a part of the time helps them as much as the main skill
	for _, helper in ipairs(result.helpers or {}) do lasting = lasting * (helper.lasting or 1) end
	for index, group in ipairs(groups) do
		local gem = group.enabled and group.source and group.gemList[1]
		local rule = gem and BF_TRIGGERED[gem.skillId]
		if rule then
			c = c or BF_CONTEXT(lastEnv, result, hitsPerSecond(lastEnv.player.output))
			local set, active, mana, each = gem.statSet, group.mainActiveSkill, 0, {}
			charges, states = result.charges or {}, copyTable(result.states or {})
			states.ascended = {}
			for _, one in ipairs(result.ascended or {}) do if one.text then t_insert(states.ascended, { mods = BF_SPOKEN(one.text) }) end end
			build.mainSocketGroup = index
			for part, rate in pairs(rule(c)) do
				-- A number is a part of the skill itself, "Name/1" one of another skill that it triggers.
				local id, number, place = gem.skillId, part, 1
				if type(part) == "string" then
					id, number = part:match("^(%w+)/(%d)$")
					for i, effect in ipairs(effectsOf(gem)) do if effect.id == id then place = i end end
				end
				gem.statSet, group.mainActiveSkill = { [id] = tonumber(number) }, place
				local ok, env = pcall(calculate, nil, true)
				if ok and rate > 0 and env.player.mainSkill.activeEffect.grantedEffect.id == id then
					local o = env.player.output
					if (tonumber(o.Cooldown) or 0) > 0 then rate = m_min(rate, 1 / o.Cooldown) end
					-- a storm stays and hits again and again
					mana = mana + rate * (tonumber(o.ManaCost) or 0)		-- players say that it empties their mana
					local name = d.skills[gem.skillId].name .. (id ~= gem.skillId and ": " .. d.skills[id].name or "")
					local one = each[name]
					if not one then
						one = { name = name, dps = 0 }
						each[name] = one
						-- what falls anywhere in an area does not always hit the boss
						if BF_RAINS[id] then one.area, one.area2 = tonumber(o.AreaOfEffectRadiusMetres), tonumber(o.AreaOfEffectRadiusSecondaryMetres) end
					end
					one.dps = one.dps + lasting * rate * (tonumber(o.AverageDamage or (o.MainHand or {}).AverageDamage) or 0) * (o.HitSpeed and o.Duration and o.HitSpeed * o.Duration or 1)
				end
			end
			gem.statSet, group.mainActiveSkill, build.mainSocketGroup, charges, states = set, active, 1, {}, {}
			local hits = false
			for _, one in pairs(each) do if one.dps > 0 then hits = true; t_insert(found, one) end end
			if hits then result.manaCost = (result.manaCost or 0) + mana * (1 - (result.busy or 0)) end
		end
	end
	table.sort(found, function(a, b) return a.name < b.name end)
	return found
end

-- Mirage Deadeye: every ten seconds a mirage comes for five and uses the attack with projectiles that is in its gem. The best that
-- can be there is the main skill once more, with four of its supports. Of a lineage support nobody has two.
function BF_MIRAGE(result)
	local groups, main = build.skillsTab.socketGroupList, lastEnv.player.mainSkill
	local own = leadingGem(groups[1])
	if playerEnv or #result.problems > 0 or main.minion or main.activeEffect.statSet.skillFlags.totem or not own.gemData then return end
	for index, group in ipairs(groups) do
		local meta = group.enabled and group.source and group.gemList[1]
		if meta and meta.skillId == "MetaMirageDeadeyePlayer" then
			local old, active, gems, names = group.gemList, group.mainActiveSkill, { meta, copyTable(own, true) }, {}
			if old[2] then return end		-- a player's own choice stays
			for _, gem in ipairs(groups[1].gemList) do
				local effect = gem.enabled and gem.gemData and gem.gemData.grantedEffect
				if effect and effect.support and not effect.isLineage and #names < 4 then
					t_insert(gems, copyTable(gem, true))
					t_insert(names, gem.gemData.name)
				end
			end
			charges, states = result.charges or {}, copyTable(result.states or {})
			states.ascended = {}
			local alone = tonumber(calculate(nil, true).player.output.TotalDPS) or 0
			group.gemList, build.mainSocketGroup = gems, index
			local dps, mana, share = 0, 0, 0
			for place = 3, 5 do		-- the gem has two effects of its own
				group.mainActiveSkill = place
				local ok, env = pcall(calculate, nil, true)
				local skill = ok and env.player.mainSkill
				local helped = false		-- the gem does not take every attack
				for _, effect in ipairs(skill and skill.effectList or {}) do helped = helped or effect.grantedEffect.id == "SupportMirageDeadeyePlayer" end
				if helped and skill.activeEffect.grantedEffect == main.activeEffect.grantedEffect and not skill.activeEffect.statSet.skillFlags.disable then
					local o = env.player.output
					dps, mana = tonumber(o.TotalDPS) or 0, (tonumber(o.ManaCost) or 0) * (o.Speed or 0)
					for _, other in ipairs(env.player.activeSkillList) do
						local effect = other.activeEffect.grantedEffect
						if effect.id == "MirageDeadeyeSpawnPlayer" then
							local wait = effect.levels[other.activeEffect.level].cooldown / calcLib.mod(other.skillModList, other.skillCfg, "CooldownRecovery")
							share = m_min(1, calcSkillDuration(other.skillModList, other.skillCfg, other.skillData, env, env.enemyDB) / wait)
						end
					end
					break
				end
			end
			group.gemList, group.mainActiveSkill, build.mainSocketGroup, charges, states = old, active, 1, {}, {}
			-- It spends no charges, so what those bring is not in here.
			local more = alone > 0 and share * dps / alone * (1 - (result.charged or 0)) or 0
			if more < 0.005 then return end
			local chosen = own.statSet and own.statSet[own.gemData.grantedEffectId] or 1
			for _, source in ipairs(result.sources) do
				if source.name:find("hit$") and not source.minion and (source.part or chosen) == chosen then source.dps = source.dps * (1 + more) end
			end
			result.manaCost = result.manaCost + share * mana
			result.ascended = result.ascended or list()
			t_insert(result.ascended, { from = "Mirage Deadeye", says = string.format("%d%% more damage of hits. Put %s into its gem too%s",
				100 * more + 0.5, own.gemData.name, names[1] and ", with " .. table.concat(names, ", ") or "") })
			return
		end
	end
end

local function fillSpirit(want)
	if not want.groups[1] or want.groups[1].count ~= 0 then return end
	local gem = leadingGem(build.skillsTab.socketGroupList[1])
	gem.count = 1
	local env = calculate()
	local skill = env.player.mainSkill
	if not skill.skillTypes[SkillType.MultipleReservation] then return end
	local each, free = tonumber(skill.skillData.SpiritReservedBase) or 0, tonumber(env.player.output.SpiritUnreserved) or 0
	if each > 0 and free > 0 then gem.count = 1 + math.floor(free / each + 1e-6) end
end

-- A big weapon in the other hand stays there when the passive that allowed it is
-- gone. PoB only looks at that when somebody clicks.
local function handsFit()
	local items = build.itemsTab
	local right, left = items.slots["Weapon 1"], items.slots["Weapon 2"]
	local second = items.items[left.selItemId]
	if not second or not items.items[right.selItemId] then return true end
	local flags = {}
	for name, flag in pairs({ giantsBlood = "GiantsBlood", instrumentsOfPower = "InstrumentsOfPower",
			lordOfTheWilds = "LordOfTheWilds", arcaneArchery = "ArcaneArchery" }) do
		flags[name] = lastEnv.modDB:Flag(nil, flag) or false
	end
	return items:IsItemValidForSlot(second, "Weapon 2", { ["Weapon 1"] = { selItemId = right.selItemId } }, flags)
end

function bf_measure(text)
	local want = assert(loadstring(text))()
	apply(want)
	fillSpirit(want)
	playerEnv = nil
	local result = totemFacts(want.blend)
	if not handsFit() then t_insert(result.problems, "nobody can hold both of these weapons") end
	result.triggers = BF_TRIGGERS(result)
	BF_MIRAGE(result)
	if #allies > 0 then result.allies = allyFacts(result.helpers) end
	if lost then t_insert(result.problems, lost .. " is not granted by any item or passive") end
	return toJson(result)
end

-- What we found out about a build, as the settings a player would tick in PoB. Without them PoB shows a character that
-- never has Rage or a charge, and an enemy that never burns.
local SETTINGS = {
	["enemy Condition:Ignited"] = "conditionEnemyIgnited", ["enemy Condition:Burning"] = "conditionEnemyBurning",
	["enemy Condition:Chilled"] = "conditionEnemyChilled", ["enemy Condition:Shocked"] = "conditionEnemyShocked",
	["enemy ShockVal"] = "conditionShockEffect", ["enemy Condition:Poisoned"] = "conditionEnemyPoisoned",
	["enemy Condition:Bleeding"] = "conditionEnemyBleeding", ["enemy Multiplier:WitheredStack"] = "multiplierWitheredStackCount",
	["enemy FireExposure"] = "conditionEnemyFireExposure", ["enemy ColdExposure"] = "conditionEnemyColdExposure",
	["enemy LightningExposure"] = "conditionEnemyLightningExposure",
	["Condition:CritRecently"] = "conditionCritRecently", ["Condition:SkillCritRecently"] = "conditionSkillCritRecently",
	["Condition:CritInPast8Sec"] = "conditionCritInPast8Sec", ["Condition:BannerPlanted"] = "bannerPlanted",
	["Condition:UsedGlorySkillInPast20Sec"] = "conditionUsedGlorySkillInPast20Sec", ["Condition:DemonForm"] = "inDemonForm",
	["Multiplier:DemonFlameStacks"] = "demonFormStacks", ["Multiplier:RageStack"] = "multiplierRage",
	["Multiplier:SacrificialFlame"] = "multiplierSacrificialFlame", ["Multiplier:ResonanceCount"] = "configResonanceCount",
	["Multiplier:SigilOfPowerStage"] = "sigilOfPowerStages", ["Multiplier:PurpleFlamesCount"] = "purpleFlameStacks",
	["Multiplier:ScavengedPlatingStacks"] = "scavengedPlatingStacks", ["Multiplier:JaggedEdgeShards"] = "jaggedEdgeShards",
	["Multiplier:Tailwind"] = "multiplierTailwind", ["enemy SelfCritChance"] = "enemyCriticalWeaknessStacks",
	["enemy Multiplier:ShockStacks"] = "ShockStacks",
}
local function explain(result)
	local tab = build.configTab
	local input = tab.input
	for name, value in pairs(result.states or {}) do
		local setting = SETTINGS[name]
		if name:find("Exposure$") then value = value >= 15 or nil end		-- PoB only knows all of it or nothing
		if setting then input[setting] = value end
	end
	if input.enemyCriticalWeaknessStacks and input.enemyCriticalWeaknessStacks > 0 then input.conditionEnemyCriticalWeakness = true end
	local said = {}
	for _, rule in ipairs(result.ascended or {}) do t_insert(said, rule.text) end
	if said[1] then
		tab.configSets[tab.activeConfigSetId].customModsList = { { title = BF_OURS, enabled = true, text = table.concat(said, "\n") } }
	end
	for _, helper in ipairs(result.helpers or {}) do
		if helper.name == "Sigil of Power" and input.sigilOfPowerStages then input.sigilOfPowerStages = math.floor(4 * (helper.share or 1) + 0.5) end
	end
	for kind, count in pairs(result.charges or {}) do
		if count > 0 then input["use" .. kind .. "Charges"], input["override" .. kind .. "Charges"] = true, count end
	end
	local gem = leadingGem(build.skillsTab.socketGroupList[1])
	for _, rule in ipairs((result.infused or 0) >= 0.5 and gem and gem.gemData and INFUSED[gem.gemData.name] or {}) do
		if rule.flag then input.arcLightningInfused = true end
		if rule.part then gem.statSet = { [gem.gemData.grantedEffectId] = infusedPart(gem) } end
	end
	tab:BuildModList()
end

function bf_save(text)
	local want = assert(loadstring(text))()
	local entry = apply(want, true)
	fillSpirit(want)
	playerEnv = nil
	explain(totemFacts(want.blend))
	local spec = entry.spec
	-- a complete spec, so that PoB shows the same tree after import
	for id in pairs(want.choices) do spec.hashOverrides[id] = spec.allocNodes[id] end
	build.treeTab.specList = { spec }
	build.treeTab.activeSpec = 1
	local items = build.itemsTab
	items.itemOrderList = {}
	local keep = {}
	for slot in pairs(usedSlots) do
		if slot.selItemId then keep[slot.selItemId] = items.items[slot.selItemId] end		-- nil: a rune in the body
	end
	local all = items.items
	items.items = keep
	for id in pairs(keep) do t_insert(items.itemOrderList, id) end
	table.sort(items.itemOrderList)
	local xml = build:SaveDB("finder")
	items.items = all
	for id in pairs(want.choices) do spec.hashOverrides[id] = nil end
	currentGoal = nil		-- the next build starts without these settings
	build.configTab.configSets[build.configTab.activeConfigSetId].customModsList = {}
	return xml
end

-- foreign builds ---------------------------------------------------------------------
local function forget()
	allies = {}
	-- An empty build again, or the next one would wear the stranger's items.
	for _, node in pairs(build.spec and build.spec.allocNodes or {}) do
		-- PoB writes the weapon set into modifiers that all trees share
		for _, mod in ipairs((node.allocMode or 0) ~= 0 and node.modList or {}) do
			for i = #mod, 1, -1 do
				if mod[i].type == "Condition" and mod[i].var and mod[i].var:match("^WeaponSet") then table.remove(mod, i) end
			end
		end
	end
	launch.promptMsg = nil
	wipeTable(main.popups)
	build.abortSave = true			-- or PoB tries to save it, and complains that it may not
	newBuild()
	specs, itemCache, usedSlots, currentGoal, grantedCache = {}, {}, {}, nil, {}
	itemCount, cachedItems, specCount = 0, 0, 0
end

-- Names the same group every time a file is read: the n-th one of the player, or
-- the skill and the place it is granted by.
local function foreignGroups()
	local groups, count = {}, 0
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		local key
		if group.source then key = grantKey(group)
		else count = count + 1; key = "#" .. count end
		for _, gem in ipairs(group.gemList) do withoutInfusion(gem) end
		t_insert(groups, { key = key, group = group, main = i == build.mainSocketGroup })
	end
	return groups
end

-- The same treatment as our own builds get: the main skill comes first, and skills
-- of items and passives count if they are always on, see above.
-- army: the gems whose minions count too, like ",Wolf Pack,@Skeletal Warrior,". The second comes from an item.
local function useAsMain(groups, main, enemy, army)
	local list = { main.group }
	playerGroup = nil
	main.group.enabled = true
	allies = {}
	for _, entry in ipairs(groups) do
		local group = entry.group
		local gem = group.gemList[1]
		local minion = army and gem and leader(group) and leader(group).grantedEffect.minionList
			and army:find("," .. (group.source and "@" or "") .. leader(group).name .. ",", 1, true)
		if entry ~= main and group.enabled and (not group.source or minion
				or group.source ~= "Default Attack" and gem and isPersistent(gem.skillId)) then
			t_insert(list, group)
			if minion then t_insert(allies, #list) end
		end
	end
	local items = build.itemsTab
	items.activeItemSet.weaponSet = build.skillsTab:GetSocketGroupWeaponSet(main.group)
	setGoal({ enemy = enemy }, build.characterLevel, isMelee(leader(main.group)))
	setGroups(list)
	markGems(list)
end

-- Only the current passive tree is there. PoB would try to download an older one
-- and fail, so read those passives as they are today.
local function onCurrentTree(text)
	local active, count, old = tonumber(text:match('<Tree%s[^>]-activeSpec="(%d+)"')) or 1, 0, ""
	text = text:gsub("<Spec%s[^>]*>", function(tag)
		count = count + 1
		local version = tag:match('treeVersion="([^"]*)"')
		if version == latestTreeVersion then return tag end
		if count == active then old = version or "unknown" end
		return (tag:gsub('treeVersion="[^"]*"', ""):gsub("^<Spec", '<Spec treeVersion="' .. latestTreeVersion .. '"'))
	end)
	return text, old
end

local function loadForeign(text)
	local old
	text, old = onCurrentTree(text)
	currentGoal = nil
	launch.promptMsg = nil
	build.abortSave = true
	loadBuildFromXML(text, "foreign")
	if launch.promptMsg or main.mode ~= "BUILD" or main.popups[1] or not build.calcsTab or not build.calcsTab.mainEnv then
		local message = launch.promptMsg and StripEscapes(launch.promptMsg):match("Error:%s*([^\n]+)")
		error("Path of Building cannot open it" .. (message and ": " .. message or ""), 0)
	end
	-- Neither other players nor modifiers somebody typed in, and flasks and charms
	-- are not running all the time.
	local config, party, ignored = build.configTab, build.partyTab, list()
	for _, block in ipairs(config.configSets[config.activeConfigSetId].customModsList or {}) do
		if block.enabled ~= false and block.title ~= BF_OURS and (block.text or ""):match("%S") then ignored[1] = "modifiers typed in by hand" end
	end
	config.configSets[config.activeConfigSetId].customModsList = {}
	if #party.enemyModList > 0 or next(party.actor.Aura) or next(party.actor.Curse) or next(party.actor.Warcry) or next(party.actor.Link)
		or next(party.actor.modDB.mods) then t_insert(ignored, "buffs of other players") end
	party.actor = { Aura = {}, Curse = {}, Warcry = {}, Link = {}, modDB = new("ModDB"):ModDB(), output = {} }
	party.actor.modDB.actor = party.actor
	party.enemyModList = new("ModList"):ModList()
	for _, slot in pairs(build.itemsTab.slots) do
		slot.active = false
		if build.itemsTab.activeItemSet[slot.slotName] then build.itemsTab.activeItemSet[slot.slotName].active = false end
	end
	return foreignGroups(), ignored, old
end

-- how: the enemy, the gems whose minions count too with "," between, the parts of the skill that count together as
-- in bf_measure, and the key of the group that is the main skill (or nothing), with "|" between
function bf_measure_xml(text, how)
	local enemy, army, blend, key = how:match("^([^|]*)|([^|]*)|([^|]*)|(.*)$")
	blend = assert(loadstring("return " .. (blend ~= "" and blend or "nil")))()
	local ok, result = pcall(function()
		local groups = loadForeign(text)
		local main
		for _, entry in ipairs(groups) do
			if key == "" and entry.main or entry.key == key then main = main or entry end
		end
		playerEnv = nil
		if main then useAsMain(groups, main, enemy, "," .. army .. ",") else setGoal({ enemy = enemy }, build.characterLevel, false) end
		local result = totemFacts(blend)
		result.triggers = BF_TRIGGERS(result)
		BF_MIRAGE(result)
		if #allies > 0 then result.allies = allyFacts(result.helpers) end
		return toJson(result)
	end)
	forget()
	if not ok then error(result, 0) end
	return result
end

local function combined()
	local o = calculate().player.output
	return (tonumber(o.CombinedDPS) or 0) + (o.Minion and tonumber(o.Minion.CombinedDPS) or 0)
end

-- The weapons of the main skill become the first set. turn[2] == 1 if it uses the second.
local function describeGroup(entry, turn)
	local group = entry.group
	local odd, unknown, gems, supports, count = list(), list(), {}, list(), 0
	local function strange(why) if not isValueInArray(odd, why) then t_insert(odd, why) end end
	for _, gem in ipairs(group.gemList) do
		local effect = gem.gemData and gem.gemData.grantedEffect or gem.grantedEffect
		if not effect then
			if (gem.nameSpec or ""):match("%S") then t_insert(unknown, gem.nameSpec) end
		elseif gem.enabled then
			if not effect.support then
				count = count + 1
				t_insert(gems, gem)
			else
				local name = gem.gemData and gem.gemData.name or effect.name
				if supportByName[name] ~= gem.gemData then strange("a support that is not an ordinary gem") end
				if gem.level ~= 1 or (gem.quality or 0) ~= 0 or (gem.corruptLevel or 0) ~= 0 then strange("supports with a level or quality") end
				t_insert(supports, { name = name, family = gem.gemData and gem.gemData.gemFamily or name, lineage = effect.isLineage and true or false,
					level = effect.levels[1] and effect.levels[1].levelRequirement or 0, tier = gem.gemData and gem.gemData.Tier or 0 })
			end
		end
	end
	local gem = gems[1]
	local skill = { name = "", level = 1, quality = 0, count = 1, part = 1, monster = "" }
	if gem then
		local effect = gem.gemData and gem.gemData.grantedEffect or gem.grantedEffect
		local monster = effect.name:match("^Spectre") or effect.name:match("^Companion")
		skill.name = gem.gemData and gem.gemData.name or effect.name
		skill.level, skill.quality = m_max(gem.level + (gem.corruptLevel or 0), 1), gem.quality or 0
		skill.count = group.groupCount or gem.count or 1
		if gem.gemData and onlySummons(gem.gemData) then
			skill.part = gem.skillMinionSkill or 1
			if monster then skill.monster = gem.skillMinion or ""
			elseif gem.skillMinion and gem.skillMinion ~= effect.minionList[1] then strange("a chosen kind of minion") end
		else
			skill.part = gem.statSet and gem.statSet[effect.id] or 1
			if (gem.skillMinionSkill or 1) ~= 1 then strange("a chosen skill of the minion") end
		end
		local types, parts, weapons, tags = {}, list(), list(), list()
		if gem.gemData and onlySummons(gem.gemData) then
			for _, id in ipairs(d.minions[gem.skillMinion] and minionSkills(gem.skillMinion) or {}) do t_insert(parts, d.skills[id].name) end
		else
			for _, set in ipairs(effect.statSets) do t_insert(parts, set.label or "") end
		end
		for name, on in pairs(effect.weaponTypes or {}) do if on then t_insert(weapons, name) end end
		for tag, on in pairs(gem.gemData and gem.gemData.tags or {}) do if on then t_insert(tags, tag) end end
		skill.info = { parts = parts, weapons = weapons, tags = tags, text = effect.description or "",
			minion = effect.minionList and true or false,
			spirit = (effect.levels[20] or effect.levels[#effect.levels] or {}).spiritReservationFlat or 0 }

		if count > 1 then strange("several skills in one group") end
		if skillByName[skill.name] ~= gem.gemData then strange("a skill that is not an ordinary gem") end
		for id, index in pairs(gem.statSet or {}) do
			if id ~= effect.id and type(index) == "number" and index ~= 1 then strange("a chosen part of a second skill") end
		end
		for _, map in pairs(gem.skillMinionSkillStatSetIndexLookup or {}) do
			for _, index in pairs(map) do if index ~= 1 then strange("a chosen part of the minion's skill") end end
		end
		if (gem.skillPart or 1) ~= 1 or (gem.skillStageCount or 1) ~= 1 and not stagesOf(skill.name) or (gem.skillMineCount or 1) ~= 1 then strange("a chosen number of stages") end
		if gem.skillMinionItemSet then strange("items for the minion") end
		if gem.gemData and gem.gemData.grantedEffectList[2] and (gem.enableGlobal1 == false or gem.enableGlobal2 == false)
			and (gem.gemData.vaalGem or effect.hasGlobalEffect) then strange("a part of the skill is switched off") end
		if gem.corrupted and skill.level <= (gem.gemData and gem.gemData.naturalMaxLevel or 20) and skill.quality <= 20 and corruptionCounts() then
			strange("a corrupted gem")
		end
		for _, effect in ipairs(effectsOf(gem)) do
			if effect.support then strange("a skill that uses other skills") end
		end
	end
	if entry.main and (group.mainActiveSkill or 1) ~= 1 then
		strange("a skill that comes from a support")
		local used = calculate().player.mainSkill.activeEffect
		skill.name = used.grantedEffect.name
		skill.part = used.statSet and used.statSet.index or 1
	end

	-- the element as PoB saves it, with the weapon sets turned round
	local copy = copyTable(group, true)
	-- always written the same way, whoever saved the file
	copy.label, copy.includeInFullDPS, copy.mainActiveSkillCalcs = group.label or "", group.includeInFullDPS or false, 1
	copy.mainActiveSkill, copy.gemList = group.mainActiveSkill or 1, {}
	for i, gem in ipairs(group.gemList) do
		copy.gemList[i] = copyTable(gem, true)
		copy.gemList[i].statSet, copy.gemList[i].statSetCalcs = gem.statSet or {}, nil
	end
	for set = 1, 3 do copy["set" .. turn[set]] = group["set" .. set] ~= false end
	copy.slot = group.slot and weaponSetSlotName(group.slot, turn[build.itemsTab.slots[group.slot] and build.itemsTab.slots[group.slot].weaponSet or 1])
	if group.source and group.source:match("^Item:") then copy.source = "Item" end
	if not group.source then
		copy.slot = nil
		if not copy.set1 then strange("used with the other weapons") end
	end
	local node = {}
	build.skillsTab.Save({ skillSetOrderList = { 1 }, skillSets = { { socketGroupList = { copy } } } }, node)
	local raw = common.xml.ComposeXML(node[1][1]):gsub("^<%?.-%?>%s*", "")
	return { key = entry.key, main = entry.main, granted = group.source and true or false, source = copy.source or "", odd = odd, unknown = unknown, skill = skill,
		supports = supports, raw = raw, dps = entry.dps or 0,
		always = group.gemList[1] and isPersistent(group.gemList[1].skillId) and group.source ~= "Default Attack" and true or false,
		changed = (#group.gemList > 1 or group.enabled == false) and true or false, enabled = group.enabled ~= false }
end

local function describeItem(item)
	local runes, anoint = list(), ""
	local known = #item.runes > 0
	for _, name in ipairs(item.runes) do known = known and (name == "None" or d.itemMods.Runes[name] ~= nil) end
	if known then
		for _, name in ipairs(item.runes) do if name ~= "None" then t_insert(runes, name) end end
		item.runes = {}
		wipeTable(item.runeModLines)
	end
	for i, line in ipairs(item.base.type == "Amulet" and item.enchantModLines or {}) do
		local name = line.line:match("^Allocates (.+)$")
		if name and not line.disabled then
			anoint = name
			table.remove(item.enchantModLines, i)
			break
		end
	end
	local tags = list()
	for tag, on in pairs(item.base.tags or {}) do if on then t_insert(tags, tag) end end
	table.sort(tags)
	item.uniqueID = nil
	-- Uniques list all bases they ever had, in a new order every time.
	item.baseLines = { [item.baseName] = item.baseLines[item.baseName] }
	return { base = { id = item.base.id or "", name = item.baseName, type = item.base.type, subType = item.base.subType or "", tags = tags,
		level = item.base.req and item.base.req.level or 0, implicit = item.base.implicit or "" }, rarity = item.rarity, title = item.title or "",
		corrupted = item.corrupted and true or false, runes = runes, anoint = anoint, raw = item:BuildRaw() }
end

-- Items PoB dropped while loading: a base it does not know, or the wrong slot.
local function unreadItems()
	local items, names, unread = build.itemsTab, {}, list()
	for _, section in ipairs(build.xmlSectionList) do
		for _, node in ipairs(section.elem == "Items" and section or {}) do
			if node.elem == "Item" then
				local lines = {}
				for line in (type(node[1]) == "string" and node[1] or ""):gmatch("[^\n]+") do
					if #lines < 3 then t_insert(lines, (line:gsub("^%s+", ""):gsub("%s+$", ""))) end
				end
				names[node.attrib.id or ""] = (lines[1] or ""):match("^Rarity: [NM]") and lines[2] or table.concat(lines, ", ", 2)
			elseif node.elem == "ItemSet" and tonumber(node.attrib.id) == items.activeItemSetId then
				for _, slot in ipairs(node) do
					local id = slot.elem == "Slot" and slot.attrib.itemId or "0"
					local there = items.slots[slot.attrib.name or ""]
					if id ~= "0" and not (there and tostring(there.selItemId) == id) then
						t_insert(unread, (names[id] or "an item") .. " (" .. (slot.attrib.name or "?") .. ")")
					end
				end
			end
		end
	end
	return unread
end

function bf_read_xml(text)
	local ok, result = pcall(function()
		local groups, ignored, oldTree = loadForeign(text)
		local main
		for _, entry in ipairs(groups) do if entry.main then main = entry end end
		-- The group that is selected in PoB is not always the one that kills.
		local wanted = main and main.key or ""
		if main then
			useAsMain(groups, main, "Pinnacle")
			main.dps = combined()
		end
		local gem = main and leader(main.group)
		if not main or main.dps <= 0 and not (gem and gem.grantedEffect.minionList) then
			local best
			for _, entry in ipairs(groups) do
				if entry.group.enabled and entry.group.gemList[1] and entry.group.source ~= "Explode" and entry.group.source ~= "Thorns" then
					useAsMain(groups, entry, "Pinnacle")
					entry.dps = combined()
					if not best or entry.dps > best.dps then best = entry end
				end
			end
			if best and best.dps > 0 or not main then
				if main then main.main = false end
				main = best
				if main then main.main = true end
			end
		end
		if main then useAsMain(groups, main, "Pinnacle") end
		local spec, items = build.spec, build.itemsTab
		local set = items.activeItemSet.weaponSet
		local turn = { 1, 2, 3 }
		turn[1], turn[set] = set, 1

		local described, empty = list(), 0
		for _, entry in ipairs(groups) do
			if entry.group.source ~= "Explode" and entry.group.source ~= "Thorns" and entry.group.gemList[1] then
				t_insert(described, describeGroup(entry, turn))
			end
		end
		local nodes, unknown = list(), spec.allocSubgraphNodes and #spec.allocSubgraphNodes or 0
		for id, node in pairs(spec.allocNodes) do
			if node.type ~= "ClassStart" and node.type ~= "AscendClassStart" and spec.tree.nodes[id] then
				local fact = nodeFacts(id, spec.tree.nodes[id])
				local override = spec.hashOverrides[id]
				fact.choice = override and (override.variantEffectId and tostring(override.variantEffectId) or override.isAttribute and override.dn) or ""
				fact.set = (node.allocMode or 0) == 0 and 0 or turn[node.allocMode]
				fact.quest = node.isQuestReward and true or false
				fact.granted = node.isGrantedPassive and node.isFreeAllocate and not spec.tree.nodes[id].isFreeAllocate and true or false
				fact.hub = node.intuitiveLeapLikesAffecting and node.intuitiveLeapLikesAffecting[1] and node.intuitiveLeapLikesAffecting[1].id or 0
				t_insert(nodes, fact)
			end
		end
		local worn, idle = list(), 0
		for _, slot in ipairs(items.orderedSlots) do
			local item = items.items[slot.selItemId]
			if item and slot.nodeId and not spec.allocNodes[slot.nodeId] then
				idle = idle + 1
			elseif item then
				-- the same item may lie in two slots, so describe a copy
				local fact = describeItem(new("Item"):Item(item:BuildRaw()))
				fact.slot = slot.weaponSet and weaponSetSlotName(slot.slotName, turn[slot.weaponSet]) or slot.slotName
				fact.node = slot.nodeId or 0
				t_insert(worn, fact)
			end
		end
		local tattoos = list()
		for name, slot in pairs(items.runeSlots) do
			local rune = slot:GetSelValue()
			if rune and rune.name ~= "None" then t_insert(tattoos, { slot = name, rune = rune.name }) end
		end
		return toJson({ class = spec.curClassName, ascendancy = spec.curAscendClassName, level = build.characterLevel, selected = wanted,
			weaponSet = set, groups = described, nodes = nodes, items = worn, tattoos = tattoos, idleJewels = idle, unknownPassives = unknown,
			oldTree = oldTree, ignored = ignored, unread = unreadItems(), sets = m_max(#items.itemSetOrderList, #build.skillsTab.skillSetOrderList, #build.treeTab.specList) })
	end)
	forget()
	if not ok then error(result, 0) end
	return result
end

function bf_most_items(count) MOST_ITEMS = tonumber(count); return "" end

function bf_memory() return tostring(collectgarbage("count") / 1024) end
