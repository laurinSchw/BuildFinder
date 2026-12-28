-- Bridge between the build finder and Path of Building (PoB).
-- Loaded once per process after PoB has started without a window.
--
-- bf_extract()        game data as JSON
-- bf_measure(text)    one build (a Lua table as text) -> measured facts as JSON
-- bf_save(text)       the same build as PoB save file (XML)
-- bf_measure_xml(xml) facts of a foreign build under our settings

local calcs = build.calcsTab.calcs
local d = build.data
local t_insert, m_max, m_min = table.insert, math.max, math.min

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

local function treeData()
	local nodes = list()
	for id, node in pairs(build.spec.tree.nodes) do
		if build.spec.nodes[id] and not node.isOnlyImage and not node.isProxy then
			local kind = "normal"
			if node.type == "ClassStart" or node.type == "AscendClassStart" then kind = "start"
			elseif node.type == "Keystone" then kind = "keystone"
			elseif node.type == "Socket" then kind = "socket"
			elseif node.type == "Notable" then kind = "notable"
			elseif node.isAttribute then kind = "attribute" end
			local options = list()
			if node.isMultipleChoiceVariant then
				for _, option in ipairs(node.options) do t_insert(options, tostring(option.effectId)) end
			end
			local parent = 0
			if node.isMultipleChoiceOption then
				for _, other in ipairs(build.spec.nodes[id].linked) do
					if other.isMultipleChoice then parent = other.id end
				end
			end
			local links = list()
			for _, other in ipairs(node.linkedId) do t_insert(links, other) end
			local stats = list()
			for _, line in ipairs(node.sd or {}) do t_insert(stats, line) end
			t_insert(nodes, {
				id = id, name = node.dn or node.name or "", kind = kind, links = links, stats = stats,
				ascendancy = node.ascendancyName or "", options = options, parent = parent,
				free = (node.isFreeAllocate or node.isMultipleChoiceOption) and true or false,
				anoint = recipe(node),
				-- passives that only open under conditions the search does not know
				closed = (node.unlockConstraint or node.variantRequirement or node.isOnlyWeaponSet
					or node.isQuestReward or node.isQuestFlagNode or node.isGrantedPassive or node.sinister
					or node.type == "Mastery" or node.type == "OnlyImage") and true or false,
			})
		end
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
				t_insert(skills, { name = gem.name, id = id, tags = tags, weapons = weapons, types = types, parts = parts,
					level = effect.levels[1].levelRequirement or 0, maxLevel = gem.naturalMaxLevel or 20,
					spirit = level.spiritReservationFlat or 0, text = effect.description or "", kind = gem.gemType or "",
					unmodelled = hidden, fromItem = effect.fromItem and true or false, fromTree = effect.fromTree and true or false,
					minion = effect.minionList and true or false })		-- empty for spectres, the player picks the monster
				actives[gem.name] = gem
			end
		end
	end
	return skills, supports
end

local function itemData()
	local bases, mods, runes, uniques = list(), {}, list(), list()
	for id, base in pairs(d.itemBases) do
		local tags = list()
		for tag, on in pairs(base.tags or {}) do if on then t_insert(tags, tag) end end
		table.sort(tags)
		t_insert(bases, { id = id, name = base.name, type = base.type, subType = base.subType or "", tags = tags,
			level = base.req and base.req.level or 0, implicit = base.implicit or "", hidden = base.hidden and true or false,
			weapon = base.weapon and { aps = base.weapon.AttackRateBase, crit = base.weapon.CritChanceBase,
				min = base.weapon.PhysicalMin, max = base.weapon.PhysicalMax } or nil })
	end
	for _, pool in ipairs({ "Item", "Jewel" }) do
		for id, mod in pairs(d.itemMods[pool]) do
			if mod.type == "Prefix" or mod.type == "Suffix" then
				local lines, keys, weights = list(), list(), list()
				for _, line in ipairs(mod) do t_insert(lines, line) end
				for i, key in ipairs(mod.weightKey or {}) do t_insert(keys, key); t_insert(weights, mod.weightVal[i]) end
				mods[pool .. ":" .. id] = { pool = pool, type = mod.type, group = mod.group, level = mod.level or 1,
					lines = lines, keys = keys, weights = weights }
			end
		end
	end
	for name, rune in pairs(d.itemMods.Runes) do
		for slot, mod in pairs(rune) do
			local lines = list()
			for _, line in ipairs(mod) do t_insert(lines, line) end
			t_insert(runes, { name = name, slot = slot, level = mod.levelReq or 0, limit = mod.limit or 0,
				limitId = mod.limitId or name, kind = mod.type or "", lines = lines })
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
		local gem = skillByName[skill.name]
		local names = list()
		for id, other in pairs(d.gems) do
			local support = other.grantedEffect
			if support.support and not support.hidden then
				local instance = { level = 20, quality = 0, enabled = true, gemData = gem, skillId = gem.grantedEffectId }
				local active = { activeEffect = { grantedEffect = gem.grantedEffect, gemData = gem, srcInstance = instance },
					skillTypes = copyTable(gem.grantedEffect.skillTypes), minionSkillTypes = gem.grantedEffect.minionSkillTypes }
				active.actor = { enemy = { player = false } }
				active.actor.enemy.player = active.actor
				local ok, fit = pcall(calcLib.canGrantedEffectSupportActiveSkill, support, active)
				if ok and fit then t_insert(names, other.name) end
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

function bf_extract()
	local nodes, classes = treeData()
	local skills, supports = gemData()
	local bases, mods, runes, uniques = itemData()
	supportConflicts(supports)
	return toJson({ nodes = nodes, classes = classes, skills = skills, supports = supports, bases = bases,
		mods = mods, runes = runes, uniques = uniques, fits = supportFits(skills), version = launch.versionNumber })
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
	if item.quality ~= nil and (item.base.weapon or item.base.armour) then item.quality = 20 end
	if want.runes and #want.runes > 0 then
		item.itemSocketCount = #want.runes
		item.sockets = {}
		for i = 1, #want.runes do item.sockets[i] = { color = "S", group = i - 1 } end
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
	input.inDemonForm, input.companionInPresence, input.conditionChampionIntimidate = false, false, false
	input.ConcPathBypassCD, input.FlickerStrikeBypassCD, input.VigilantStrikeBypassCD = false, false, false
	input.touchedDebuffsCount, input.purpleFlameStacks, input.SecondsSinceInevitableCrit = 0, 0, 0
	input.multiplierDarkWhisper, input.multiplierLeviathanScale = 0, 0
	input.enemyCriticalWeaknessStacks = 0
	input.DisableEHPGainOnBlock = true
	input.enemyIsBoss = goal.enemy
	input.enemySizePreset = "Medium"
	input.presetBossSkills = "None"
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
local function isPersistent(skillId)
	local effect = d.skills[skillId]
	local types = effect and effect.skillTypes
	return types and (types[SkillType.Persistent] or types[SkillType.HasReservation]) and not effect.minionList
		and not types[SkillType.Triggered] and not types[SkillType.Meta] and not types[SkillType.Herald]
end

local function grantedGroups(level)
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
	end
	if #names == 0 then return {} end
	table.sort(names)
	local key = level .. "|" .. table.concat(names, "|")
	local found = grantedCache[key]
	if not found then
		-- PoB creates these groups itself, but only in its main calculation
		found = {}
		wipeGlobalCache()
		calcs.initEnv(build, "MAIN")
		for _, group in ipairs(build.skillsTab.socketGroupList) do
			local gem = group.gemList[1]
			if group.source and group.source ~= "Default Attack" and gem and isPersistent(gem.skillId) then
				group.displayGemList, group.displaySkillList = nil, nil
				t_insert(found, group)
			end
		end
		wipeTable(build.skillsTab.skillSets[build.skillsTab.activeSkillSetId].removedSocketGroupList)
		grantedCache[key] = found
	end
	return found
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

local function apply(want)
	setGoal(want.goal, want.level, isMelee(skillByName[want.groups[1].skill]))
	local entry = specFor(want.class, want.ascendancy)
	local spec = entry.spec
	build.spec = spec
	for id, node in pairs(spec.allocNodes) do node.alloc = false end
	local alloc, notables, smith = {}, 0, 0
	for id, node in pairs(entry.base) do node.alloc = true; alloc[id] = node end
	for _, id in ipairs(want.nodes) do
		local node = spec.nodes[id]
		if not node then error("unknown passive " .. id) end
		if want.choices[id] then node = chosenNode(entry, id, want.choices[id]) end
		node.alloc, node.allocMode = true, 0
		alloc[id] = node
		if node.type == "Notable" then
			notables = notables + 1
			if node.applyToArmour then smith = smith + 1 end
		end
	end
	spec.allocNodes = alloc
	spec.allocatedNotableCount, spec.allocatedSmithBodyArmourNodeCount = notables, smith
	spec.allocatedMasteryCount, spec.allocatedMasteryTypeCount, spec.allocatedMasteryTypes = 0, 0, {}
	wipeTable(spec.jewels)

	local items = build.itemsTab
	for slot in pairs(usedSlots) do slot.selItemId = 0; usedSlots[slot] = nil end
	if cachedItems > MOST_ITEMS then
		itemCache, grantedCache, cachedItems = {}, {}, 0
		wipeTable(items.items)
	end
	for slotName, itemWant in pairs(want.items) do
		local slot = items.slots[slotName]
		if not slot then error("no slot " .. slotName) end
		local item = makeItem(itemWant)
		slot.selItemId = item.id
		if items.activeItemSet[slotName] then items.activeItemSet[slotName].selItemId = item.id end
		if slot.nodeId then spec.jewels[slot.nodeId] = item.id end
		usedSlots[slot] = true
	end

	local function makeGroups()
	local groups = {}
	for i, group in ipairs(want.groups) do
		local gems = {}
		local gem = skillByName[group.skill]
		if not gem then error("unknown gem " .. group.skill) end
		t_insert(gems, { gemId = gem.id, nameSpec = gem.name, level = m_min(group.level, gem.naturalMaxLevel or 20), quality = group.quality,
			enabled = true, enableGlobal1 = true, enableGlobal2 = true, count = group.count or 1, corrupted = false, corruptLevel = 0,
			statSet = { [gem.grantedEffectId] = group.part }, statSetCalcs = {} })
		if onlySummons(gem) then
			gems[1].statSet, gems[1].skillMinionSkill = {}, group.part
			gems[1].skillMinion = group.monster ~= "" and group.monster or nil
		end
		for _, name in ipairs(group.supports) do
			local support = supportByName[name]
			if not support then error("unknown support " .. name) end
			t_insert(gems, { gemId = support.id, nameSpec = support.name, level = 1, quality = 0, enabled = true,
				enableGlobal1 = true, enableGlobal2 = true, count = 1, corrupted = false, corruptLevel = 0, statSet = {}, statSetCalcs = {} })
		end
		groups[i] = { label = "", enabled = true, gemList = gems, mainActiveSkill = 1, mainActiveSkillCalcs = 1 }
		build.skillsTab:ProcessSocketGroup(groups[i])
	end
	return groups
	end
	local skills = build.skillsTab
	local function setGroups(value)
		bindMonsters(value)
		skills.socketGroupList = value
		skills.skillSets[skills.activeSkillSetId].socketGroupList = value
		build.mainSocketGroup = 1
	end
	setGroups(makeGroups())
	local extra = grantedGroups(want.level)
	-- PoB's main calculation leaves marks in the gems it saw, so start with new ones
	local own = makeGroups()
	for _, group in ipairs(extra) do t_insert(own, group) end
	setGroups(own)
	return entry
end

-- measuring ------------------------------------------------------------------------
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

local function facts(env)
	local o, skill = env.player.output, env.player.mainSkill
	local effect = skill.activeEffect.grantedEffect
	local data = skill.skillData
	local n = function(name) return tonumber(o[name]) or 0 end
	local problems = list()
	local flags = skill.activeEffect.statSet.skillFlags or {}
	if flags.disable or skill.disableReason then t_insert(problems, skill.disableReason or "the skill cannot be used like this") end
	local sources = list()
	-- The damage of one actor, the character or one of its minions.
	local function deals(o, data, count, more)
		local n = function(name) return tonumber(o[name]) or 0 end
		local function add(name, dps, source)
			if dps and dps > 0 then
				for key, value in pairs(more or {}) do if source[key] == nil then source[key] = value end end
				source.name, source.dps = name, dps
				t_insert(sources, source)
			end
		end
		local perHit = n("HitChance") / 100 * (o.HitSpeed or o.Speed or 0) * (o.DpsMultiplier or 1) * count
		local interval = (o.Speed or 0) > 0 and 1 / o.Speed or nil
		local lasting = o.HitSpeed and o.Duration and o.Speed and not data.triggered
		add("hit", n("TotalDPS") * count, { duration = lasting and o.Duration or nil, interval = lasting and interval or nil,
			lasting = lasting and true or false, uses = o.Speed, count = count })
		-- Of the rest an enemy only suffers from the strongest one, however many cause it.
		add("damage over time", n("TotalDot"), { kind = "dot", duration = o.Duration, interval = interval, lasting = o.Duration and true or false })
		for _, ailment in ipairs({ "Bleed", "Ignite", "Poison" }) do
			add(ailment:lower(), n(ailment .. "DPS"), { kind = "ailment", chance = n(ailment .. "Chance") / 100, hits = perHit,
				duration = n(ailment .. "Duration") })
		end
		add("impale", n("ImpaleDPS") * count, { count = count })
	end
	deals(o, data, 1)
	local minion, minions = env.minion, nil
	if minion and minion.mainSkill then
		local used, out = minion.mainSkill, o.Minion
		local count, need = minionCount(env, skill)
		local using = used.activeEffect.grantedEffect
		minions = { name = minion.minionData.name, skill = using.name, id = using.id, count = count, need = need or "",
			typed = calcs.getActiveSkillCount(skill), level = minion.level, dps = out.TotalDPS or 0, combined = out.CombinedDPS or 0,
			speed = out.Speed or 0, cooldown = out.Cooldown or 0, range = minion.minionData.attackRange or 0,
			melee = using.skillTypes[SkillType.Melee] and true or false, onlyAverage = used.skillData.showAverage and true or false,
			commanded = used.skillModList:Flag(used.skillCfg, "Condition:CommandableSkill") and true or false,
			later = (skill.activeEffect.srcInstance.skillMinionSkill or 1) > 1, noAttackTime = minion.minionData.attackTime == 0 }
		if used.activeEffect.statSet.skillFlags.disable then t_insert(problems, used.disableReason or "the minion cannot use its skill") end
		-- With no known number the damage of one shows what is left out.
		deals(out, used.skillData, need and m_max(count, 1) or count, { minion = true })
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
	local curses, marks = 0, 0
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		local gem = group.gemList[1] and group.gemList[1].gemData
		if gem then
			local types = gem.grantedEffect.skillTypes
			if types[SkillType.Mark] then marks = marks + 1
			elseif types[SkillType.AppliesCurse] and i > 1 then curses = curses + 1 end
		end
	end
	return {
		sources = sources, ehp = n("TotalEHP"), maxHits = hits, life = n("Life"), mana = n("Mana"), energyShield = n("EnergyShield"),
		manaCost = n("ManaPerSecondCost") + n("ManaPercentPerSecondCost") / 100 * n("Mana"),
		manaGain = n("ManaRegenRecovery") + n("ManaLeechGainRate") + n("ManaOnHitRate"),
		lifeCost = n("LifePerSecondCost") + n("LifePercentPerSecondCost") / 100 * n("Life"),
		lifeGain = n("LifeRegenRecovery") + n("LifeLeechGainRate") + n("LifeOnHitRate"),
		spirit = n("Spirit"), spiritUsed = n("Spirit") - (tonumber(o.SpiritUnreserved) or n("Spirit")),
		curses = curses, curseLimit = o.EnemyCurseLimit or 1, marks = marks, markLimit = o.EnemyMarkLimit or 1,
		resists = { n("FireResist"), n("ColdResist"), n("LightningResist") }, chaosResist = n("ChaosResist"),
		chaosImmune = env.modDB:Flag(nil, "ChaosInoculation") and true or false,
		missingAttributes = missing, missingBy = reasons, problems = problems,
		speed = o.Speed or 0, hitSpeed = o.HitSpeed or 0, cooldown = o.Cooldown or 0, crit = n("CritChance"),
		onlyAverage = data.showAverage and true or false,
		hitChance = n("HitChance"), area = tonumber(o.AreaOfEffectRadiusMetres) or 0,
		area2 = tonumber(o.AreaOfEffectRadiusSecondaryMetres) or 0, combined = n("CombinedDPS"),
		movement = n("EffectiveMovementSpeedMod"), minions = minions,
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

local function calculate(conditions)
	wipeGlobalCache()
	build.outputRevision = (build.outputRevision or 0) + 1
	local env = calcs.initEnv(build, "CALCULATOR", conditions and { conditions = conditions } or nil)
	if env.player.mainSkill.minion then prepareMinions(env) end
	calcs.perform(env)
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

local function cautiousFacts()
	local env = calculate()
	local result = facts(env)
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
	weaker.ehp = m_min(other.ehp, result.ehp)
	weaker.hopefulHit = result.hopefulHit
	return weaker
end

function bf_measure(text)
	local want = assert(loadstring(text))()
	apply(want)
	return toJson(cautiousFacts())
end

function bf_save(text)
	local want = assert(loadstring(text))()
	local entry = apply(want)
	local spec = entry.spec
	-- a complete spec, so that PoB shows the same tree after import
	for id, pick in pairs(want.choices) do spec.hashOverrides[id] = spec.allocNodes[id] end
	build.treeTab.specList = { spec }
	build.treeTab.activeSpec = 1
	local items = build.itemsTab
	items.itemOrderList = {}
	local keep = {}
	for slot in pairs(usedSlots) do keep[slot.selItemId] = items.items[slot.selItemId] end
	local all = items.items
	items.items = keep
	for id in pairs(keep) do t_insert(items.itemOrderList, id) end
	table.sort(items.itemOrderList)
	local xml = build:SaveDB("finder")
	items.items = all
	for id in pairs(want.choices) do spec.hashOverrides[id] = nil end
	return xml
end

function bf_measure_xml(text, enemy)
	loadBuildFromXML(text, "foreign")
	currentGoal = nil
	-- The same treatment of granted skills as in our own builds, see above.
	local main = build.skillsTab.socketGroupList[build.mainSocketGroup]
	setGoal({ enemy = enemy }, build.characterLevel, isMelee(main and main.gemList[1] and main.gemList[1].gemData))
	local groups = {}
	for _, group in ipairs(build.skillsTab.socketGroupList) do
		local gem = group.gemList[1]
		if group == main or not group.source or gem and isPersistent(gem.skillId) then
			t_insert(groups, group)
			if group == main then build.mainSocketGroup = #groups end
		end
	end
	build.skillsTab.socketGroupList = groups
	local ok, result = pcall(function() return toJson(cautiousFacts()) end)
	-- An empty build again, or the next one would wear the stranger's items.
	newBuild()
	specs, itemCache, usedSlots, currentGoal, grantedCache = {}, {}, {}, nil, {}
	itemCount, cachedItems, specCount = 0, 0, 0
	if not ok then error(result, 0) end
	return result
end

function bf_most_items(count) MOST_ITEMS = tonumber(count); return "" end

function bf_memory() return tostring(collectgarbage("count") / 1024) end
