-- How many monsters a skill can touch, for builds that are made for maps. Only asked when the enemy is no boss. What
-- these numbers mean for each skill is in reach.py. Runs before bridge.lua, which asks for every part of the damage.
local function boss() return build.configTab.input.enemyIsBoss ~= "None" end

-- Supports make everything weaker that is hit after the first target. PoB leaves that out or asks for the number of targets.
local LATER = { ["support_chain_hit_damage_+%_final_after_chaining"] = "afterChain", ["support_fork_forked_projectile_damage_+%_final"] = "afterFork",
	["support_pierce_projectile_damage_+%_final_if_pierced_enemy"] = "afterPierce", ["support_pierce_damage_+%_final_per_pierced_target"] = "afterPierce" }

-- used: the main skill, or what a minion uses. o: the results of it.
function BF_REACH(o, used)
	if boss() then return end
	local flags = used.activeEffect.statSet.skillFlags or {}
	local n = function(name, needs) return needs and tonumber(o[name]) or 0 end
	local found = { afterChain = 1, afterFork = 1, afterPierce = 1, radius = n("AreaOfEffectRadiusMetres", true), radius2 = n("AreaOfEffectRadiusSecondaryMetres", true),
		projectiles = n("ProjectileCount", flags.projectile), pierce = n("PierceCount", flags.projectile),
		chain = n("ChainMax", flags.chaining), fork = n("ForkCountMax", flags.projectile),
		swing = n("WeaponRangeMetre", flags.melee), strikes = n("StrikeTargets", flags.melee),
		wider = math.sqrt(tonumber(o.AreaOfEffectMod) or 1) }
	for _, effect in ipairs(used.effectList or {}) do
		local sets = effect.grantedEffect.support and effect.grantedEffect.statSets or {}
		for _, stat in ipairs(sets[1] and sets[1].constantStats or {}) do
			if LATER[stat[1]] then found[LATER[stat[1]]] = found[LATER[stat[1]]] * (1 + stat[2] / 100) end
		end
	end
	return found
end

-- What all parts of the main skill have in common.
function BF_PACK(env)
	if boss() then return end
	local o = env.player.output
	return { life = build.data.monsterLifeTable[env.enemyLevel], rate = tonumber(o.CastRate) or 0,
		walking = (tonumber(o.MovementSpeedWhileUsingSkillPercent) or 0) / 100,
		-- part of what it takes to stun or freeze a monster that it has not happened to yet, for each hit
		stuns = (tonumber(o.HeavyStunBuildupAvg) or 0) / 100, freezes = (tonumber(o.FreezeBuildupAvg) or 0) / 100 }
end
