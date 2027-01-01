-- How many monsters a skill can touch, for builds that are made for maps. Only asked when the enemy is no boss. What
-- these numbers mean for each skill is in reach.py. Runs before bridge.lua, which asks for every part of the damage.
local function boss() return build.configTab.input.enemyIsBoss ~= "None" end

-- used: the main skill, or what a minion uses. o: the results of it.
function BF_REACH(o, used)
	if boss() then return end
	local flags = used.activeEffect.statSet.skillFlags or {}
	local n = function(name, needs) return needs and tonumber(o[name]) or 0 end
	return { radius = n("AreaOfEffectRadiusMetres", true), radius2 = n("AreaOfEffectRadiusSecondaryMetres", true),
		projectiles = n("ProjectileCount", flags.projectile), pierce = n("PierceCount", flags.projectile),
		chain = n("ChainMax", flags.chaining), fork = n("ForkCountMax", flags.projectile),
		swing = n("WeaponRangeMetre", flags.melee), strikes = n("StrikeTargets", flags.melee),
		wider = math.sqrt(tonumber(o.AreaOfEffectMod) or 1) }
end

-- What all parts of the main skill have in common.
function BF_PACK(env)
	if boss() then return end
	local o = env.player.output
	return { life = build.data.monsterLifeTable[env.enemyLevel], rate = tonumber(o.CastRate) or 0,
		walking = (tonumber(o.MovementSpeedWhileUsingSkillPercent) or 0) / 100 }
end
