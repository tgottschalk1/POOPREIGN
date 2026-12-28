"""Read-only helpers for the owner's Unity 6 Hollow Knight installation."""
from UnityPy.classes.PPtr import PPtr
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
from UnityPy.helpers.TypeTreeNode import TypeTreeNode


class Source:
    def __init__(self, environment, data_dir):
        self.env = environment
        self.generator = TypeTreeGenerator(self.unity_version(environment))
        self.generator.load_local_dll_folder(str(data_dir / "Managed"))
        self.nodes = {}

    @staticmethod
    def unity_version(environment):
        """Version of the first serialized file (bundles keep theirs inside)."""
        for f in environment.files.values():
            if hasattr(f, "unity_version"):
                return f.unity_version
            for sub in getattr(f, "files", {}).values():
                if hasattr(sub, "unity_version"):
                    return sub.unity_version
        raise ValueError("no serialized file in the environment")

    def read(self, obj):
        script = obj.parse_monobehaviour_head().m_Script.read()
        namespace = getattr(script, "m_Namespace", "")
        name = namespace + "." + script.m_ClassName if namespace else script.m_ClassName
        key = script.m_AssemblyName, name
        if key not in self.nodes:
            fields = self.generator.get_nodes_up(*key).to_dict_list()
            for field in fields:
                children = field.get("m_Children", [])
                if children and children[0].m_Type == "Array":
                    element = children[0].m_Children[1]
                    # Generator 0.0.10 labels string[] as string and int[] as
                    # int. UnityPy otherwise reads a scalar instead of a vector.
                    if not (field["m_Type"] == "string" and element.m_Type == "char"):
                        field["m_Type"] = "vector"
                field.pop("m_Children", None)
                # The generated MonoBehaviour base omits the alignment after
                # m_Enabled. Compare against Unity's actual serialized header.
                if field["m_Name"] == "m_Enabled" and field["m_Level"] == 1:
                    field["m_MetaFlag"] = 16384
            self.nodes[key] = TypeTreeNode.from_list(fields)
        return obj.read_typetree(nodes=self.nodes[key])

    @staticmethod
    def ref(owner, pointer):
        return PPtr(**pointer, assetsfile=owner.assets_file).deref()
