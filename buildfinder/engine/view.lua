-- Shows a finished build the way Path of Building does: its own side bar, its
-- own item texts, its own tree. Runs after bridge.lua, in a process of its own.
local t_insert, m_sqrt, m_atan2, m_pi = table.insert, math.sqrt, math.atan2, math.pi

local function list() return setmetatable({}, { __jsontype = "array" }) end
local json = require("dkjson")
local function round(x) return math.floor(x * 10 + 0.5) / 10 end

-- A line between two passives, straight or along a circle, as PassiveTree.lua draws it.
local function curve(tree, a, b, orbit)
	local r, cx, cy
	if orbit ~= 0 and tree.orbitRadii[math.abs(orbit) + 1] then
		r = tree.orbitRadii[math.abs(orbit) + 1] * tree.scaleImage
		local dx, dy = b.x - a.x, b.y - a.y
		local dist = m_sqrt(dx * dx + dy * dy)
		if dist >= r * 2 or dist == 0 then return end
		local perp = m_sqrt(r * r - dist * dist / 4) * (orbit > 0 and 1 or -1)
		cx, cy = a.x + dx / 2 + perp * (dy / dist), a.y + dy / 2 - perp * (dx / dist)
	elseif orbit == 0 and a.g == b.g and a.o == b.o then
		r = tree.orbitRadii[a.o + 1] * tree.scaleImage
		cx, cy = a.group.x * tree.scaleImage, a.group.y * tree.scaleImage
	else
		return
	end
	local from, to = m_atan2(a.y - cy, a.x - cx), m_atan2(b.y - cy, b.x - cx)
	if from > to then from, to = to, from end
	if to - from >= m_pi then from, to = to, from end
	return { round(cx), round(cy), round(r), math.floor(from * 1000) / 1000, math.floor(to * 1000) / 1000 }
end

function bf_tree()
	local tree, spec = build.spec.tree, build.spec
	local nodes, links, seen = list(), list(), {}
	local function shown(node)
		return node and node.x and spec.nodes[node.id] and not node.isOnlyImage and not node.isProxy and node.type ~= "Mastery"
			and not (node.group and node.group.isProxy)
	end
	for id, node in pairs(tree.nodes) do
		if shown(node) then
			local stats = list()
			for _, line in ipairs(node.sd or {}) do t_insert(stats, line) end
			t_insert(nodes, { id = id, x = round(node.x), y = round(node.y), name = node.dn or node.name or "", type = node.type,
				asc = node.ascendancyName or "", stats = stats })
			for _, link in ipairs(node.connections or {}) do
				local other = tree.nodes[link.id]
				local key = other and (id < other.id and id .. "-" .. other.id or other.id .. "-" .. id)
				if shown(other) and not seen[key] and node.type ~= "ClassStart" and other.type ~= "ClassStart"
					and node.ascendancyName == other.ascendancyName then
					seen[key] = true
					t_insert(links, { a = id, b = other.id, arc = curve(tree, node, other, link.orbit or 0) })
				end
			end
		end
	end
	return json.encode({ nodes = nodes, links = links })
end

local function tooltipLines(fill)
	local tooltip = new("Tooltip"):Tooltip()
	fill(tooltip)
	local lines = list()
	for _, line in ipairs(tooltip.lines) do
		if line.text and line.text:match("Tip: ") then		-- keys that only work in Path of Building
		elseif line.text and line.text ~= "" then t_insert(lines, line.text)
		elseif #lines > 0 and lines[#lines] ~= "" then t_insert(lines, "") end
	end
	while lines[#lines] == "" do lines[#lines] = nil end
	return lines
end

function bf_view(xml)
	loadBuildFromXML(xml, "view")
	runCallback("OnFrame")
	build.itemsTab.showStatDifferences = false
	local stats = list()
	for _, line in ipairs(build.controls.statBox.list) do
		if line[1] then t_insert(stats, { label = line[1], value = line[2] or "" })
		elseif #stats > 0 and stats[#stats].label ~= "" then t_insert(stats, { label = "", value = "" }) end
	end
	local items = list()
	for _, name in ipairs(build.itemsTab.runeSlotOrder) do
		local slot = build.itemsTab.runeSlots[name]
		local rune = slot:GetSelValue()
		if rune and rune.name ~= "None" and slot:IsShown() then
			local lines = list()
			t_insert(lines, rune.name); t_insert(lines, "")
			for _, line in ipairs(rune.lines) do t_insert(lines, line) end
			t_insert(items, { slot = name, name = rune.name, title = "", base = rune.name, rarity = "NORMAL", lines = lines })
		end
	end
	for _, slot in ipairs(build.itemsTab.orderedSlots) do
		local item = build.itemsTab.items[slot.selItemId]
		if item and slot:IsShown() then
			t_insert(items, { slot = slot.nodeId and "Jewel" or slot.slotName, node = slot.nodeId, name = item.name, title = item.title or "",
				base = item.baseName, rarity = item.rarity,
				lines = tooltipLines(function(tooltip) build.itemsTab:AddItemTooltip(tooltip, item) end) })
		end
	end
	local groups = list()
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		local gems = list()
		for _, gem in ipairs(group.gemList) do
			local effect = gem.gemData and gem.gemData.grantedEffect or gem.grantedEffect
			t_insert(gems, { name = gem.nameSpec, level = gem.level, quality = gem.quality, color = gem.color or "^7",
				support = effect and effect.support and true or false, text = effect and effect.description or "" })
		end
		if group.source ~= "Default Attack" then		-- what every weapon or shield can do is no skill of the build
			t_insert(groups, { main = i == build.mainSocketGroup, source = group.source or "", gems = gems })
		end
	end
	local allocated = list()
	for id in pairs(build.spec.allocNodes) do t_insert(allocated, id) end
	table.sort(allocated)
	local changed = list()			-- passives with a choice, as they are now
	for id, node in pairs(build.spec.hashOverrides) do
		local lines = list()
		for _, line in ipairs(node.sd or {}) do t_insert(lines, line) end
		t_insert(changed, { id = id, name = node.dn, stats = lines })
	end
	return json.encode({ class = build.spec.curClassName, ascendancy = build.spec.curAscendClassName, level = build.characterLevel,
		dps = build.calcsTab.mainOutput.CombinedDPS or 0, stats = stats, items = items, groups = groups, nodes = allocated, changed = changed })
end
