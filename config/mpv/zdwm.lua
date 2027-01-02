local utils = require "mp.utils"
local path = mp.get_opt("zdwm-theme")
local previous

-- The theme publisher atomically switches the generated directory.
local function update_theme()
    local file = io.open(path, "r")
    if not file then return end
    local data = file:read("*a")
    file:close()
    if previous == data then return end
    local theme = utils.parse_json(data)
    if not theme then return end
    previous = data
    mp.set_property("osd-color", theme["osd-color"])
    mp.set_property("osd-outline-color", theme["osd-outline-color"])
    local opts = mp.get_property_native("options/script-opts")
    opts["uosc-color"] = theme["uosc-color"]
    mp.set_property_native("options/script-opts", opts)
end

update_theme()
mp.add_periodic_timer(2, update_theme)

mp.add_key_binding("MBTN_RIGHT", "menu", function()
    mp.commandv("script-binding", "uosc/menu-blurred")
end)

mp.add_key_binding("Alt+p", "pip", function()
    mp.set_property_bool("fullscreen", false)
    mp.commandv("cycle", "ontop")
end)
