# Legacy catalog, plugin source, or packaged Agent Plugins manifest.
def registered_publisher($id):
  $owners[0][$id].publisher // error("unregistered plugin \($id)");

if .id then
  if .id | contains("/") then .id
  else registered_publisher(.id) + "/" + .id end
else
  (.extensions["io.github.chogng.extensions"].publisher // registered_publisher(.name)) + "/" + .name
end
