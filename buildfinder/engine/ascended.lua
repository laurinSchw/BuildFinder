-- What the big passives of ascendancies are worth. Runs before bridge.lua, which asks bf_ascended for every build.
local m_min, m_max, t_insert = math.min, math.max, table.insert
BF_OURS = "Build Finder"		-- the title of modifiers in an import code that come from here, they are not read back

-- Passives of ascendancies that PoB reads but cannot put into a number, because it depends on the fight. The rules
-- of the game are those of its own keyword texts. A rule is found by its line, not by the name of the passive, because
-- some are chosen from a list. Each says what it is worth on average, in words that PoB understands, so that the import
-- code can carry it. nil: nothing for this build.
local HIT_EVERY = 5			-- seconds until a boss hits somebody who dodges, estimated
local HELD = 4				-- seconds a boss stays heavily stunned
local WEAK_LIFE = 0.45		-- of the enemy's life lies in a revealed weakness
local WEAK = 1.2			-- while it does, everybody who sees it deals so much more
local function more(percent, what) return percent >= 0.5 and string.format("%d%% more %s", math.floor(percent + 0.5), what) or nil end
-- How often per second hits cause an ailment, once for each hit at most.
local function ailing(c, name)
	local chance = m_max(c.n(name .. "ChancePerHit"), c.n(name .. "Chance"), c.n(name .. "ChanceOnHit"))
	return c.hits * m_min(chance / 100, 1)
end
local function held(c) return (c.f.stuns or 0) + (c.f.freezes or 0) + (c.f.electrocutes or 0) end
-- Valour comes at 2 a second from a boss nearby, and 4 for every 10 Glory that a banner takes. With 40 somebody is
-- Honourbound until strikes have used it up, 5 each, and gains none. Rage and Valour take each other away.
-- -> how long both parts take, and strikes in the second one
local function honourbound(c)
	local valour, glory, most = 2, 0, 40 + c.env.modDB:Sum("BASE", nil, "MaximumValour") - 50		-- PoB still says 50
	if ((c.found or c.f.states or {})["Multiplier:RageStack"] or 0) > 0 then return end
	for _, one in ipairs(c.f.beside or {}) do if one.name:find("Banner$") then glory = glory + 100 / one.every end end
	local strikes = c.types[SkillType.Strike] and m_min(c.uses, 4) or 0
	return most / (valour + 0.4 * glory), strikes > 0 and most / 5 / strikes or 20, strikes, most
end
-- Skills of passives that hit by themselves, beside what the player uses: parts of the skill by their number -> how
-- often per second. Their own cooldown is a limit on top.
BF_TRIGGERED = {
	HollowResonancePlayer = function(c) return { [1] = c.crits } end,
	HollowFocusPlayer = function(c) return { [2] = c.hits > 0 and 1 / 2.05 or 0 } end,		-- the bell rings with the first hit
	-- Which of the three it is goes by the attributes.
	ElementalExpressionTriggeredPlayer = function(c)
		local all = c.n("Str") + c.n("Dex") + c.n("Int")
		if all <= 0 or not c.types[SkillType.Melee] then return {} end
		return { [2] = c.crits * c.n("Str") / all, [3] = c.crits * c.n("Int") / all, [4] = c.crits * c.n("Dex") / all }
	end,
	WeaponmasterTriggeredBladePillarPlayer = function(c) return { [1] = c.types[SkillType.Slam] and c.uses or 0 } end,
	-- A storm of the element that the hit had most of.
	ElementalStormPlayer = function(c)
		if not c.types[SkillType.Spell] then return {} end
		local best, most = nil, 0
		for part, kind in pairs({ [2] = "Fire", [3] = "Lightning", [4] = "Cold" }) do
			if c.n(kind .. "HitAverage") > most then best, most = part, c.n(kind .. "HitAverage") end
		end
		return best and { [best] = c.crits } or {}
	end,
	-- One of three disasters every 0.75 seconds: a meteor, nine hailstones, or three pulses and a last strike.
	ApocalypsePlayer = function(c)
		local every, lasts = c.beside("Apocalypse")
		if not every then return {} end
		local each = lasts / 0.75 / 3 / every
		return { ["ApocalypseFirePlayer/1"] = each, ["ApocalypseColdPlayer/1"] = 9 * each,
			["ApocalypseLightningPlayer/1"] = 3 * each, ["ApocalypseLightningPlayer/2"] = each }
	end,
	HonourboundBladeEmpowermentPlayer = function(c)
		local gains, spends, strikes = honourbound(c)
		return gains and { ["HonourboundBladeShockwavePlayer/1"] = strikes * spends / (gains + spends) } or {}
	end,
	-- While the player is not at the anvil, every melee attack is a stronger one.
	TemperWeaponPlayer = function(c)
		return c.beside("Temper Weapon") and { ["TemperWeaponCombustionPlayer/1"] = m_min(c.uses, c.hits) } or {}
	end,
	-- A disk that hits every 0.15 seconds as long as it is there.
	SandDiskPlayer = function(c) return { [1] = c.f.stuns or 0 } end,
	-- Four darts fly in a cross, one of them finds the boss.
	ReleaseDartsPlayer = function(c) return { [1] = c.types[SkillType.Hazard] and c.hits or 0 } end,
	-- Each charge brings one surge of every element, and each attack with projectiles uses up one of every element.
	AmazonTriggerElementalSurgePlayer = function(c)
		local t = c.types
		if not t[SkillType.Attack] or not (t[SkillType.Projectile] or t[SkillType.GroundTargetedProjectile]) or t[SkillType.Melee] then return {} end
		local each = c.n("Speed") * m_min(1, (c.f.charged or 0) * c.count("when you consume a charge, trigger elemental surge to gain 1 fire surge"))
		return { [1] = each, [2] = each, [3] = each }
	end,
}
-- Parts of them that fall anywhere in an area, so not all of it touches the boss.
BF_RAINS = { ApocalypseColdPlayer = true }
-- Skills of passives that a player uses beside the main skill -> seconds between two uses and how long it lasts.
-- Their time and mana count like those of curses, see usedEvery in bridge.lua.
BF_OF_PASSIVES = {
	-- 100 Glory from hits with elemental damage, 20 from each, twice a second at most. None while the last one goes on.
	ApocalypsePlayer = function(env, other, hits, ways)
		local o, main = env.player.output, env.player.mainSkill
		local hand, elemental = o.MainHand or o, 0
		for _, kind in ipairs({ "Fire", "Cold", "Lightning" }) do elemental = elemental + (tonumber(o[kind .. "HitAverage"] or hand[kind .. "HitAverage"]) or 0) end
		if elemental <= 0 or hits <= 0 or main.minion or main.activeEffect.statSet.skillFlags.totem then return end
		local glory = m_min(hits, MOST_GLORIOUS) * 20 * calcLib.mod(other.skillModList, other.skillCfg, "GloryGeneration")
		for _, way in ipairs(ways) do if way.event == "gloryEverySecond" then glory = glory + way.chance end end
		local lasts = calcSkillDuration(other.skillModList, other.skillCfg, other.skillData, env, env.enemyDB)
		local cast = other.activeEffect.grantedEffect.castTime / calcLib.mod(other.skillModList, other.skillCfg, "Speed")
		return cast + lasts + 100 / glory, lasts
	end,
	-- Four blows on the anvil, each makes three melee attacks stronger.
	TemperWeaponPlayer = function(env, other)
		local o, main = env.player.output, env.player.mainSkill
		local uses = o.HitSpeed or o.Speed or 0
		if not main.skillTypes[SkillType.Melee] or not main.skillTypes[SkillType.Attack] or uses <= 0 or main.activeEffect.statSet.skillFlags.totem then return end
		local time = 4 * other.activeEffect.grantedEffect.castTime / calcLib.mod(other.skillModList, other.skillCfg, "Speed") + 0.083
		return time + 12 / uses, nil, time
	end,
	MetaMirageDeadeyePlayer = function() end,		-- comes by itself, see BF_MIRAGE
	-- Only for a skill that is used whenever it is ready and does not stay until the next time.
	TimeSnapPlayer = function(env, other)
		local o = env.player.output
		local wait = tonumber(o.Cooldown) or 0
		if wait <= 0 or (o.Speed or 0) * wait < 0.95 or (o.Duration or 0) >= wait then return end
		local level = other.activeEffect.grantedEffect.levels[other.activeEffect.level] or {}
		return (level.cooldown or 40) / calcLib.mod(other.skillModList, other.skillCfg, "CooldownRecovery")
	end,
}
-- What the rules look at: how often the main skill is used, hits and is critical.
function BF_CONTEXT(env, f, hits)
	local o, main = env.player.output, env.player.mainSkill
	local hand = o.MainHand or o
	local c = { o = o, f = f, env = env, types = main.skillTypes, hits = hits, uses = o.HitSpeed or o.Speed or 0,
		n = function(name) return tonumber(o[name] or hand[name]) or 0 end }
	c.crits = hits * c.n("CritChance") / 100
	c.sum = function(name) return main.skillModList:Sum("BASE", main.skillCfg, name) end
	c.count = function(text)		-- how many passives say this
		local count = 0
		for _, node in pairs(env.allocNodes) do
			for _, line in ipairs(node.ascendancyName and node.sd or {}) do if line:lower() == text then count = count + 1; break end end
		end
		return count
	end
	c.beside = function(name)		-- seconds between two uses of something beside the main skill, and how long it lasts
		for _, one in ipairs(f.beside or {}) do if one.name == name then return one.every, one.lasts end end
	end
	c.chaos = c.n("ChaosHitAverage") > 0 or c.n("PoisonDPS") > 0
	return c
end
local ASCENDED = {
	-- Witchhunter. Concentration is 30 % of the life and goes down as fast as it. On the way the bonus grows, then it is full.
	["deal up to 40% more damage to enemies based on their missing concentration"] = function(c)
		return c.has["enemies have maximum concentration equal to 30% of their maximum life"] and more(0.3 * 20 + 0.7 * 40, "Damage")
	end,
	-- The first hit takes 5 to 30 % of all life, the last 5 % of a boss are culled.
	["decimating strike"] = function() return more(100 / (1 - 0.175) - 100, "Damage") end,
	["culling strike"] = function() return more(100 / (1 - 0.05) - 100, "Damage") end,
	-- Deadeye. One stack for every use, all are gone when somebody hits.
	["gain tailwind on skill use"] = function(c)
		local full = 10 / m_max(c.uses, 0.01)
		local stacks = full < HIT_EVERY and 10 - 5 * full / HIT_EVERY or c.uses * HIT_EVERY / 2
		c.found["Multiplier:Tailwind"] = math.floor(stacks + 0.5)
		c.says("%d Tailwind", math.floor(stacks + 0.5))
	end,
	-- A mark that a critical hit uses up comes back after five seconds, the weakness lasts eight.
	["apply 10 critical weakness to enemies when consuming a mark on them"] = function(c)
		if c.has["grants skill: called shots"] and c.crits > 0 then
			c.found["enemy SelfCritChance"] = math.floor(10 * m_min(1, 8 / (5 + 1 / c.crits)))
			c.says("%d critical weakness", c.found["enemy SelfCritChance"])
		end
	end,
	-- Titan
	["25% more damage against heavy stunned enemies"] = function(c)
		local crushing = c.has["your hits are crushing blows"] and 1 / 0.7 or 1		-- stuns at 70 % already
		return more(25 * m_min(1, (c.f.stuns or 0) * crushing * HELD), "Damage with Hits")
	end,
	-- Amazon. In a weakness the enemy falls faster, so it is there for a smaller part of the time than of the life.
	["reveal weaknesses against rare and unique enemies"] = function(c)
		local fast = c.has["40% increased skill speed while an enemy with an open weakness is in your presence"]
		local there = WEAK * 1.25 * (fast and 1.25 or 1)
		local time = WEAK_LIFE / there / (1 - WEAK_LIFE + WEAK_LIFE / there)
		return more(time * (WEAK * 125 - 100), "Damage"), fast and string.format("%d%% increased Skill Speed", 40 * time) or nil
	end,
	-- Invoker. Ailments bring 1 Fury, five times a second at most for each kind, freezing and electrocuting 6.
	["grants skill: unbound avatar"] = function(c)
		local fury = 6 * ((c.f.freezes or 0) + (c.f.electrocutes or 0))
		for _, name in ipairs({ "Chill", "Shock", "Ignite" }) do fury = fury + m_min(ailing(c, name), 5) end
		if fury <= 0 then return end
		local lasts = 9.9
		return more(50 * lasts / m_max(lasts + 100 / fury, 12), "Elemental Damage")
	end,
	-- Acolyte of Chayula. Ten seconds, then twenty without.
	["grants skill: archon of chayula"] = function(c)
		if c.chaos then return more(20 / 3, "Physical Damage"), more(20 / 3, "Chaos Damage") end
	end,
	-- The training stacks five times and the Keeper hits all the time. A bit less, it has to get there first.
	["you and your keeper of the flame melee hits grant the other flame training"] = function(c)
		return c.types[SkillType.Attack] and c.types[SkillType.Melee] and c.has["grants skill: keeper of the flame"]
			and "Attacks Gain 16% of Damage as Extra Chaos Damage" or nil
	end,
	-- Martial Artist. Immobilising a boss brings 20, every attack and every hit taken costs one.
	["100% surpassing chance per enemy power to gain mountain's teachings on immobilising an enemy, up to a maximum of 30"] = function(c)
		if not c.types[SkillType.Attack] then return end
		return more(15 * m_min(1, 20 * held(c) / (c.uses + 1 / HIT_EVERY)), "Attack Damage")
	end,
	-- Chronomancer. An echo deals half of the damage, a repeat takes 5 % longer.
	["cascadable spells have 20% chance to echo"] = function(c)
		local t = c.types
		if not t[SkillType.Spell] or t[SkillType.Channel] or t[SkillType.Triggered] then return end
		local times = (t[SkillType.Cascadable] and 1.1 or 1) * (t[SkillType.Multicastable] and 1.2 / 1.01 or 1)
		if times > 1 then c.raw("DPS", "MORE", math.floor(100 * times - 99.5)) end
	end,
	-- A quarter of all hits comes a second time after twelve seconds. Casting it takes time.
	["grants skill: inevitable agony"] = function(c) if c.hits > 0 then c.onHits(1.16) end end,
	-- Lich. Only as often as there is a charge.
	["spells which do not already consume power charges consume a power charge if able to deal 40% more damage"] = function(c)
		local charges = (c.f.chargeRates or {}).Power or 0
		if c.types[SkillType.Spell] and c.uses > 0 then return more(40 * m_min(1, charges / c.uses), "Spell Damage") end
	end,
	-- Warbringer. Ten stacks as long as nobody uses them up.
	["gain a stack of jade every second"] = function() return "10% additional Physical Damage Reduction" end,
	-- Stormweaver
	["targets can be affected by two of your shocks at the same time"] = function(c)
		if c.found["enemy Condition:Shocked"] then
			c.found["enemy Multiplier:ShockStacks"] = 2
			c.says("two shocks at a time")
		end
	end,
	-- The buff goes from 60 % speed to none and back, the area the other way round.
	["grants sands of time"] = function() return "30% increased Skill Speed", "30% increased Area of Effect" end,
	-- Titan. Every second slam has 30 % more damage.
	["every second slam skill you use yourself is ancestrally boosted"] = function(c)
		if c.types[SkillType.Slam] then return more(15, "Damage") end
	end,
	-- Infernalist. Ten seconds of every thirty or fifteen, standing in it.
	["grants skill: covenant of beidat"] = function(c) if c.types[SkillType.Spell] then return more(15 / 3, "Spell Damage") end end,
	["grants skill: covenant of ghorr"] = function() return more(15 * 2 / 3, "Damage over Time") end,
	-- Assassin. The mark goes with every immobilisation and brings eight seconds of a strong weakness.
	["grants skill: assassin's mark"] = function(c)
		if held(c) > 0 then
			c.found["enemy SelfCritChance"] = math.floor(14 * m_min(1, 8 * held(c)) + 0.5)
			c.says("%d critical weakness", c.found["enemy SelfCritChance"])
		end
	end,
	-- Infiltrator. Somebody has to blind the enemy.
	["you have stolen sight while a blinded enemy is in your presence"] = function(c)
		if c.sum("BlindChance") * c.hits / 100 < 0.5 then return end		-- it lasts four seconds
		return "20% more Accuracy Rating", "20% more Evasion Rating", "30% increased Critical Hit Chance"
	end,
	-- Oracle. Every nine seconds one cast is stronger.
	["grants skill: align fate"] = function(c)
		local t = c.types
		if t[SkillType.Spell] and not t[SkillType.Channel] and c.uses > 0 then return more(30 * m_min(1, 1 / (9.15 * c.uses)), "Spell Damage") end
	end,
	-- Blood Mage. What is reserved nobody has to take away.
	["targets cursed by you have at least 15% of life reserved"] = function(c)
		return (c.f.curses or 0) > 0 and more(100 / 0.85 - 100, "Damage") or nil
	end,
	-- Lich. It costs 5 % of the energy shield each time, and only a part of the fight lets it recharge.
	["spells for which this sacrifice was fully made deal 30% more damage"] = function(c)
		local lost = 0.05 * c.n("EnergyShield") * c.uses
		if not c.types[SkillType.Spell] or lost <= 0 then return end
		return more(30 * m_min(1, (c.n("EnergyShieldRecharge") / 2 + m_max(c.n("EnergyShieldRegenRecovery"), 0)) / lost), "Spell Damage")
	end,
	-- Knight. Each Valour is worth 1 %, and while Honourbound it counts as full.
	["gain 4 valour every 2 seconds while a rare or unique monster is in your presence"] = function(c)
		local gains, spends, _, most = honourbound(c)
		if not gains then return end
		local valour = most * (gains / 2 + spends) / (gains + spends)
		return more(valour, "Armour"), more(valour, "Evasion Rating")
	end,
	-- Chronomancer. All uses of a skill that has to wait are back at once. They cost what the others cost.
	["grants skill: time snap"] = function(c)
		local every, o = c.beside("Time Snap"), c.o
		if not every then return end
		local more = (tonumber(o.StoredUses) or 1) * o.Cooldown / every
		if o.HitSpeed and o.Duration then more = m_min(more, o.Cooldown / o.Duration - 1) end		-- a storm that is always there
		c.moreUses(1 + more)
		c.raw("DPS", "MORE", math.floor(100 * more))
	end,
	-- Disciple of Varashta. Ruzhan strikes every four seconds, and the exposure lasts as long.
	["grants skill: ruzhan, the blazing sword"] = function(c)
		if c.hits <= 0 then return end
		for _, kind in ipairs({ "Fire", "Cold", "Lightning" }) do
			c.found["enemy " .. kind .. "Exposure"] = m_max(c.found["enemy " .. kind .. "Exposure"] or 0, 27)
		end
	end,
}
local parsed = {}		-- line -> what PoB makes of it
function BF_SPOKEN(line)
	if parsed[line] == nil then
		local list, rest = modLib.parseMod(line)
		if not list or rest and rest:match("%S") then error("PoB does not understand: " .. line) end
		for _, mod in ipairs(list) do mod.source = "Finder" end
		parsed[line] = list
	end
	return parsed[line]
end
function bf_ascended(env, f, found, hits)
	local has, any = {}, false
	for _, node in pairs(env.allocNodes) do
		if node.ascendancyName then
			for _, line in ipairs(node.sd or {}) do
				line = line:lower():gsub("\n", " ")
				has[line] = node.dn or node.name or true
				any = any or ASCENDED[line]
			end
		end
	end
	if not any or env.player.mainSkill.minion then return false end
	local rules, changed = {}, false
	local c = BF_CONTEXT(env, f, hits)
	c.found, c.has = found, has
	local from
	c.says = function(what, ...) t_insert(rules, { from = from, says = string.format(what, ...), mods = {} }) end
	c.onHits = function(factor)
		rules.hits = (rules.hits or 1) * factor
		t_insert(rules, { from = from, says = string.format("%d%% more damage of hits", 100 * factor - 99.5), mods = {} })
	end
	c.moreUses = function(factor) rules.uses = (rules.uses or 1) * factor end		-- what they cost, the damage is not in here
	c.raw = function(name, type, value)
		t_insert(rules, { from = from, says = string.format("%d%% more damage", value), mods = { modLib.createMod(name, type, value, from) } })
	end
	for line, rule in pairs(ASCENDED) do
		if has[line] then
			from = has[line]
			for _, text in pairs({ rule(c) }) do
				if text then t_insert(rules, { from = from, text = text, says = text, mods = BF_SPOKEN(text) }) end
			end
			changed = true
		end
	end
	if rules[1] or rules.hits then
		table.sort(rules, function(a, b) return a.from .. a.says < b.from .. b.says end)
		found.ascended = rules
	end
	return changed
end

-- Every line that has a rule, so that a test can see whether the game still says it.
function bf_rules()
	local lines = {}
	for line in pairs(ASCENDED) do t_insert(lines, line) end
	table.sort(lines)
	return table.concat(lines, "\n")
end
