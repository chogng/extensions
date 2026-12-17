# Legacy catalog, plugin source, or packaged Agent Plugins manifest.
if .id then
  .id as $id |
  if $id | contains("/") then $id
  else ($owners[0][$id].publisher // error("unregistered plugin \($id)")) + "/" + $id end
else
  .extensions["io.github.chogng.extensions"].publisher + "/" + .name
end
