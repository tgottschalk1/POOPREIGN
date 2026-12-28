import java.io.*;
import java.lang.reflect.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

import net.minecraft.SharedConstants;
import net.minecraft.client.model.geom.LayerDefinitions;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.server.Bootstrap;

/**
 * Minecraft reference lab, offline half: runs the game's own client code (26.3 jar, unobfuscated) to export what the
 * Nightreign import needs exactly as Minecraft defines it.
 *
 *   layers                     list every model layer (ModelLayerLocation)
 *   model <layer> <out.json>   baked model: part tree, initial poses, cube polygons (pixel units, normalized UV)
 *   anim <layer> <model class> <render state class> <frames.json> <out.json>
 *                              runs the model's own setupAnim once per frame with the render-state fields given in
 *                              frames.json ({"frames":[{"walkAnimationPos":1.2,...},...]}; numbers, booleans, enum
 *                              constant names) and records every part's pose (same depth-first order as "model")
 *   entity <id> <out.json>     registered size / eye height / category and every default attribute value
 *
 * Run through tools/minecraft/mc_lab.py (classpath, JDK and output folders).
 */
public final class McLab {
    static Map<ModelLayerLocation, LayerDefinition> roots;

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        roots = LayerDefinitions.createRoots();
        switch (args[0]) {
            case "layers" -> roots.keySet().stream().map(Object::toString).sorted().forEach(System.out::println);
            case "model" -> write(args[2], model(layer(args[1])));
            case "anim" -> write(args[5], anim(layer(args[1]), args[2], args[3], args[4]));
            case "entity" -> write(args[2], entity(args[1]));
            default -> throw new IllegalArgumentException("unknown command " + args[0]);
        }
    }

    static LayerDefinition layer(String name) {
        for (var e : roots.entrySet()) if (e.getKey().toString().equals(name)) return e.getValue();
        throw new IllegalArgumentException("no model layer " + name);
    }

    @SuppressWarnings("unchecked")
    static <T> T field(Object o, String name) throws ReflectiveOperationException {
        Field f = o.getClass().getDeclaredField(name);
        f.setAccessible(true);
        return (T) f.get(o);
    }

    static String model(LayerDefinition def) throws ReflectiveOperationException {
        ModelPart root = def.bakeRoot();
        StringBuilder sb = new StringBuilder("{\"parts\":[");
        List<String> parts = new ArrayList<>();
        part(root, "root", -1, parts);
        sb.append(String.join(",", parts)).append("]}");
        return sb.toString();
    }

    /** Depth-first; each part records its parent index, initial pose and polygons in its own local space. */
    static void part(ModelPart p, String name, int parent, List<String> out) throws ReflectiveOperationException {
        int index = out.size();
        out.add(null);
        List<ModelPart.Cube> cubes = field(p, "cubes");
        Map<String, ModelPart> children = field(p, "children");
        StringBuilder sb = new StringBuilder();
        sb.append(String.format(Locale.ROOT, "{\"name\":\"%s\",\"parent\":%d,\"pos\":[%s,%s,%s],\"rot\":[%s,%s,%s],\"scale\":[%s,%s,%s],\"visible\":%b,\"cubes\":[",
                name, parent, p.x, p.y, p.z, p.xRot, p.yRot, p.zRot, p.xScale, p.yScale, p.zScale, p.visible));
        List<String> cs = new ArrayList<>();
        for (ModelPart.Cube c : cubes) {
            StringBuilder cb = new StringBuilder(String.format(Locale.ROOT, "{\"min\":[%s,%s,%s],\"max\":[%s,%s,%s],\"polys\":[",
                    c.minX, c.minY, c.minZ, c.maxX, c.maxY, c.maxZ));
            List<String> ps = new ArrayList<>();
            for (ModelPart.Polygon poly : c.polygons) {
                List<String> vs = new ArrayList<>();
                for (ModelPart.Vertex v : poly.vertices())
                    vs.add(String.format(Locale.ROOT, "[%s,%s,%s,%s,%s]", v.x(), v.y(), v.z(), v.u(), v.v()));
                ps.add(String.format(Locale.ROOT, "{\"n\":[%s,%s,%s],\"v\":[%s]}", poly.normal().x(), poly.normal().y(), poly.normal().z(), String.join(",", vs)));
            }
            cb.append(String.join(",", ps)).append("]}");
            cs.add(cb.toString());
        }
        sb.append(String.join(",", cs)).append("]}");
        out.set(index, sb.toString());
        for (var e : children.entrySet()) {
            String child = e.getKey();
            part(e.getValue(), child, index, out);
        }
    }

    static void order(ModelPart p, List<ModelPart> out) throws ReflectiveOperationException {
        out.add(p);
        Map<String, ModelPart> children = field(p, "children");
        for (ModelPart c : children.values()) order(c, out);
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    static void assign(Object state, String name, com.google.gson.JsonElement value) throws ReflectiveOperationException {
        if (name.equals("holdingItem")) {  // the main hand holds something (models branch on ItemStackRenderState.isEmpty)
            for (String hand : new String[]{"rightHandItemState", "leftHandItemState"}) {
                Object item = state.getClass().getField(hand).get(state);
                item.getClass().getMethod("clear").invoke(item);
                if (value.getAsBoolean() && hand.equals("rightHandItemState")) item.getClass().getMethod("newLayer").invoke(item);
            }
            return;
        }
        Field f = state.getClass().getField(name);
        Class<?> t = f.getType();
        if (t == float.class) f.setFloat(state, value.getAsFloat());
        else if (t == double.class) f.setDouble(state, value.getAsDouble());
        else if (t == int.class) f.setInt(state, value.getAsInt());
        else if (t == boolean.class) f.setBoolean(state, value.getAsBoolean());
        else if (t.isEnum()) f.set(state, Enum.valueOf((Class<Enum>) t, value.getAsString()));
        else throw new IllegalArgumentException("unsupported render state field " + name + " : " + t);
    }

    static String anim(LayerDefinition def, String modelClass, String stateClass, String framesPath) throws Exception {
        ModelPart root = def.bakeRoot();
        Object model = Class.forName(modelClass).getConstructor(ModelPart.class).newInstance(root);
        Object state = Class.forName(stateClass).getConstructor().newInstance();
        Method setup = null;
        for (Method m : model.getClass().getMethods())
            if (m.getName().equals("setupAnim") && m.getParameterCount() == 1 && m.getParameterTypes()[0].isInstance(state)
                    && (setup == null || setup.getParameterTypes()[0].isAssignableFrom(m.getParameterTypes()[0]))) setup = m;
        if (setup == null) throw new IllegalStateException("no setupAnim(" + stateClass + ") on " + modelClass);
        List<ModelPart> parts = new ArrayList<>();
        order(root, parts);
        var frames = com.google.gson.JsonParser.parseString(Files.readString(Paths.get(framesPath))).getAsJsonObject().getAsJsonArray("frames");
        StringBuilder sb = new StringBuilder("{\"frames\":[");
        for (int i = 0; i < frames.size(); i++) {
            for (var e : frames.get(i).getAsJsonObject().entrySet()) assign(state, e.getKey(), e.getValue());
            for (ModelPart p : parts) p.resetPose();
            setup.invoke(model, state);
            if (i > 0) sb.append(',');
            List<String> ps = new ArrayList<>();
            for (ModelPart p : parts)
                ps.add(String.format(Locale.ROOT, "[%s,%s,%s,%s,%s,%s,%s,%s,%s,%d]", p.x, p.y, p.z, p.xRot, p.yRot, p.zRot,
                        p.xScale, p.yScale, p.zScale, p.visible ? 1 : 0));
            sb.append('[').append(String.join(",", ps)).append(']');
        }
        return sb.append("]}").toString();
    }

    @SuppressWarnings("unchecked")
    static String entity(String id) {
        var type = net.minecraft.core.registries.BuiltInRegistries.ENTITY_TYPE.getValue(net.minecraft.resources.Identifier.parse(id));
        var dim = type.getDimensions();
        StringBuilder sb = new StringBuilder(String.format(Locale.ROOT,
                "{\"id\":\"%s\",\"width\":%s,\"height\":%s,\"eye_height\":%s,\"category\":\"%s\",\"fire_immune\":%b,\"attributes\":{",
                id, dim.width(), dim.height(), dim.eyeHeight(), type.getCategory(), type.fireImmune()));
        if (net.minecraft.world.entity.ai.attributes.DefaultAttributes.hasSupplier(type)) {
            var supplier = net.minecraft.world.entity.ai.attributes.DefaultAttributes.getSupplier(
                    (net.minecraft.world.entity.EntityType<? extends net.minecraft.world.entity.LivingEntity>) type);
            List<String> at = new ArrayList<>();
            for (var holder : net.minecraft.core.registries.BuiltInRegistries.ATTRIBUTE.asHolderIdMap()) {
                if (supplier.hasAttribute(holder))
                    at.add(String.format(Locale.ROOT, "\"%s\":%s", holder.getRegisteredName(), supplier.getBaseValue(holder)));
            }
            sb.append(String.join(",", at));
        }
        return sb.append("}}").toString();
    }

    static void write(String path, String text) throws IOException {
        Path p = Paths.get(path);
        Files.createDirectories(p.toAbsolutePath().getParent());
        Files.writeString(p, text, StandardCharsets.UTF_8);
        System.out.println("wrote " + p);
    }
}
