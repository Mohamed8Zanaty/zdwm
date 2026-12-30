-- Keep Yazi's width-aware tab labels, mouse targets and native task display.
Tabs.height = function() return 1 end
require("session"):setup { sync_yanked = true }
require("zoxide"):setup { update_db = true }

local available = ""
local function disk()
    local cwd = tostring(cx.active.current.cwd)
    if cwd:sub(1, 1) ~= "/" then return end
    ya.async(function()
        local out = Command("df"):arg({ "-h", "--output=avail", "--", cwd }):output()
        if out and out.status.success then
            available = out.stdout:match("(%S+)%s*$") .. " free "
            ui.render()
        end
    end)
end
Header:children_add(function(self)
    if self._area.w < 58 then return "" end
    return ui.Span(available):style(th.mgr.cwd)
end, 500, Header.RIGHT)
Status:children_add(function(self)
    local h = self._current.hovered
    if not h or self._area.w < 74 then return "" end
    return os.date(" %Y-%m-%d %H:%M  ", math.floor(h.cha.mtime or 0))
end, 500, Status.RIGHT)
Header:children_add(function(self)
    local count, sum = #self._tab.selected, 0
    if count == 0 or count > 500 or self._area.w < 76 then return "" end
    for _, f in pairs(self._tab.selected) do
        if f.cha.is_dir then return "" end
        sum = sum + f.cha.len
    end
    return ya.readable_size(sum) .. " "
end, 750, Header.RIGHT)

-- Opt-in restoration stores only local directories, never selection or history.
local restore = os.getenv("ZDWM_RESTORE")
local function changed()
    disk()
    if not restore or restore == "" then return end
    local paths = {}
    for i = 1, #cx.tabs do
        local path = tostring(cx.tabs[i].current.cwd)
        if path:sub(1, 1) == "/" then paths[#paths+1] = path end
    end
    if #paths == 0 then return end
    local tmp = restore .. "." .. os.getenv("YAZI_ID")
    local file = io.open(tmp, "w")
    if file then
        file:write(table.concat(paths, "\0"))
        file:close()
        os.rename(tmp, restore)
    end
end
ps.sub("cd", changed)
ps.sub("tab", changed)

-- Keep the full filename in the status line and during search and rename.
if os.getenv("ZDWM_EXTENSIONS") == "no" then
    local original = Entity.highlights
    function Entity:highlights()
        local file = self._file
        local matches = file:highlights()
        if file.cha.is_dir or (matches and #matches > 0) then return original(self) end
        return ui.printable(file.name:match("^(.+)%.[^.]+$") or file.name)
    end
end
