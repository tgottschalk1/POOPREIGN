import java.io.*;
import java.lang.reflect.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;

import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.phys.Vec3;

/**
 * Minecraft reference lab, live half: the game's own dedicated server (26.3) in this JVM, an isolated superflat world
 * (extracted/minecraft/reflab, never the owner's saves), a fake survival player the mobs target exactly as a real
 * one, and a per-tick recorder.
 *
 *   McRefLab <lab dir> <out dir> <scenario>...      scenario = mob:script:seconds[:field,field...]
 *     mob     entity id without namespace (zombie, creeper ...)
 *     script  stand (player still), kite (player backs away at walking speed), circle (radius 6 at 4.3 m/s),
 *             far (player 20 blocks away, still); angry / angrykite = stand / kite with the mob provoked by the
 *             player (neutral mobs: Enderman, Iron Golem - hurt by and targeting the player)
 *     fields  private fields of the mob to record (e.g. swell for the creeper)
 * Writes <out dir>/<mob>_<script>.jsonl: {"t":tick,"mob":{...},"player":{...},"new":[entities spawned]}.
 */
public final class McRefLab {
    static MinecraftServer server;

    public static void main(String[] args) throws Exception {
        Path lab = Paths.get(args[0]).toAbsolutePath(), out = Paths.get(args[1]).toAbsolutePath();
        Files.createDirectories(lab);
        Files.createDirectories(out);
        Files.writeString(lab.resolve("server.properties"), String.join("\n",
                "online-mode=false", "level-type=minecraft\\:flat", "generate-structures=false", "spawn-monsters=false",
                "spawn-animals=false", "difficulty=normal", "gamemode=survival", "server-port=25599", "enable-rcon=false",
                "motd=Nightreign reference lab", "pause-when-empty-seconds=-1", "view-distance=4", "simulation-distance=4", "level-name=reflab", "") );
        // The owner's Minecraft licence covers running the game's server locally; documented in MINECRAFT_IMPORT_PROGRESS.md.
        Files.writeString(lab.resolve("eula.txt"), "eula=true\n");
        System.setProperty("user.dir", lab.toString());
        Thread starter = new Thread(() -> {
            try { net.minecraft.server.Main.main(new String[]{"--nogui", "--universe", lab.toString(), "--world", "reflab"}); }
            catch (Throwable e) { e.printStackTrace(); }
        }, "reflab-starter");
        starter.start();
        server = findServer();
        while (!server.isReady()) Thread.sleep(200);
        System.out.println("reflab: server ready");
        run(server, "gamerule spawn_mobs false");
        run(server, "gamerule spawn_monsters false");
        run(server, "gamerule spawn_patrols false");
        run(server, "gamerule spawn_phantoms false");
        run(server, "gamerule advance_time false");
        run(server, "gamerule advance_weather false");
        run(server, "time set midnight");
        run(server, "forceload add -48 -48 48 48");
        Thread.sleep(1500);
        try {
            for (int i = 2; i < args.length; i++) scenario(out, args[i]);
        } catch (Throwable e) {
            e.printStackTrace();
            System.out.println("reflab: failed " + e);
            server.halt(false);
            System.exit(1);
        }
        System.out.println("reflab: done");
        server.halt(false);
        System.exit(0);
    }

    /** MinecraftServer.spin's "Server thread" runs a lambda holding an AtomicReference to the server. */
    static MinecraftServer findServer() throws Exception {
        for (int i = 0; i < 600; i++) {
            for (Thread t : Thread.getAllStackTraces().keySet()) {
                if (!t.getName().equals("Server thread")) continue;
                Field holderField = Thread.class.getDeclaredField("holder");
                holderField.setAccessible(true);
                Object holder = holderField.get(t);
                Field taskField = holder.getClass().getDeclaredField("task");
                taskField.setAccessible(true);
                Object task = taskField.get(holder);
                for (Field f : task.getClass().getDeclaredFields()) {
                    f.setAccessible(true);
                    if (f.get(task) instanceof AtomicReference<?> ref && ref.get() instanceof MinecraftServer s) return s;
                }
            }
            Thread.sleep(100);
        }
        throw new IllegalStateException("server thread not found");
    }

    static void run(MinecraftServer s, String command) throws Exception {
        onServer(() -> s.getCommands().performPrefixedCommand(s.createCommandSourceStack().withSuppressedOutput(), command));
    }

    static void onServer(Runnable r) throws Exception {
        var f = new java.util.concurrent.CompletableFuture<Void>();
        server.execute(() -> { try { r.run(); f.complete(null); } catch (Throwable e) { f.completeExceptionally(e); } });
        f.get();
    }

    /** A survival player with a connection that drops every packet (no client). */
    static ServerPlayer fakePlayer(ServerLevel level) throws Exception {
        var profile = new com.mojang.authlib.GameProfile(UUID.nameUUIDFromBytes("reflab".getBytes()), "RefLab");
        var player = new ServerPlayer(server, level, profile, net.minecraft.server.level.ClientInformation.createDefault());
        var connection = new net.minecraft.network.Connection(net.minecraft.network.protocol.PacketFlow.SERVERBOUND);
        player.connection = new net.minecraft.server.network.ServerGamePacketListenerImpl(server, connection, player,
                net.minecraft.server.network.CommonListenerCookie.createInitial(profile, false)) {
            @Override public void send(net.minecraft.network.protocol.Packet<?> packet) {}
            @Override public void send(net.minecraft.network.protocol.Packet<?> packet, io.netty.channel.ChannelFutureListener l) {}
        };
        player.setGameMode(net.minecraft.world.level.GameType.SURVIVAL);
        level.addNewPlayer(player);
        return player;
    }

    @SuppressWarnings("unchecked")
    static <T> T field(Object o, String name) {
        for (Class<?> c = o.getClass(); c != null; c = c.getSuperclass()) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return (T) f.get(o);
            } catch (NoSuchFieldException ignored) {
            } catch (IllegalAccessException e) { throw new RuntimeException(e); }
        }
        return null;
    }

    static String goals(Mob mob, String selector) {
        Object sel = field(mob, selector);
        List<String> names = new ArrayList<>();
        try {
            Set<?> wrapped = (Set<?>) sel.getClass().getMethod("getAvailableGoals").invoke(sel);
            for (Object w : wrapped) {
                if ((boolean) w.getClass().getMethod("isRunning").invoke(w)) {
                    Object g = w.getClass().getMethod("getGoal").invoke(w);
                    names.add("\"" + g.getClass().getSimpleName() + "\"");
                }
            }
        } catch (ReflectiveOperationException e) { names.add("\"?\""); }
        return "[" + String.join(",", names) + "]";
    }

    static String vec(Vec3 v) { return String.format(Locale.ROOT, "[%.4f,%.4f,%.4f]", v.x, v.y, v.z); }

    static void scenario(Path out, String spec) throws Exception {
        String[] p = spec.split(":");
        String mobId = p[0], script = p[1];
        int ticks = (int) (Double.parseDouble(p[2]) * 20);
        String[] extra = p.length > 3 ? p[3].split(",") : new String[0];
        ServerLevel level = server.overworld();
        final ServerPlayer[] player = new ServerPlayer[1];
        final Mob[] mob = new Mob[1];
        final double floor = -60.0;  // superflat surface (bedrock, 2 dirt, grass at y -64..-61)
        onServer(() -> {
            try {
                List<Entity> old = new ArrayList<>();
                for (Entity e : level.getAllEntities()) if (e != null && !(e instanceof ServerPlayer)) old.add(e);
                old.forEach(Entity::discard);
                player[0] = level.getPlayers(pl -> true).stream().findFirst().orElse(null);
                if (player[0] == null) player[0] = fakePlayer(level);
                player[0].teleportTo(0.5, floor, 0.5);
                player[0].setHealth(20);
                double z = script.equals("far") ? 20.5 : 10.5;
                var type = net.minecraft.core.registries.BuiltInRegistries.ENTITY_TYPE.getValue(net.minecraft.resources.Identifier.parse("minecraft:" + mobId));
                Entity e = type.create(level, net.minecraft.world.entity.EntitySpawnReason.COMMAND);
                e.snapTo(0.5, floor, z, 180, 0);
                if (e instanceof Mob m) m.finalizeSpawn(level, level.getCurrentDifficultyAt(e.blockPosition()), net.minecraft.world.entity.EntitySpawnReason.COMMAND, null);
                level.addFreshEntityWithPassengers(e);
                mob[0] = (Mob) e;
                if (script.startsWith("angry")) {  // as if the player had hit it (HurtByTargetGoal / NeutralMob anger)
                    mob[0].setLastHurtByPlayer(player[0], 100);
                    mob[0].setLastHurtByMob(player[0]);
                    mob[0].setTarget(player[0]);
                    if (mob[0] instanceof net.minecraft.world.entity.NeutralMob n) n.setPersistentAngerTarget(net.minecraft.world.entity.EntityReference.of(player[0]));
                }
            } catch (Exception ex) { throw new RuntimeException(ex); }
        });
        Path file = out.resolve(mobId + "_" + script + ".jsonl");
        try (BufferedWriter w = Files.newBufferedWriter(file, StandardCharsets.UTF_8)) {
            Set<UUID> known = new HashSet<>();
            for (int t = 0; t < ticks; t++) {
                final int tick = t;
                final StringBuilder line = new StringBuilder();
                onServer(() -> {
                    Mob m = mob[0];
                    ServerPlayer pl = player[0];
                    // scripted player (server-side position; a real client would move it the same way)
                    double px = pl.getX(), pz = pl.getZ();
                    switch (script) {
                        case "kite", "angrykite" -> { if (m.isAlive()) { Vec3 d = pl.position().subtract(m.position()).multiply(1, 0, 1).normalize(); px += d.x * 0.2158; pz += d.z * 0.2158; } }
                        case "circle" -> { double a = tick * 0.2158 / 6.0; px = 0.5 + Math.cos(a) * 6; pz = 0.5 + Math.sin(a) * 6; }
                        default -> {}
                    }
                    if (script.endsWith("kite") || script.equals("circle")) pl.teleportTo(px, floor, pz);
                    float hp = pl.getHealth();
                    Vec3 knock = pl.getDeltaMovement();
                    pl.setHealth(20);
                    StringBuilder mb = new StringBuilder();
                    if (m.isAlive()) {
                        mb.append(String.format(Locale.ROOT, "{\"pos\":%s,\"yRot\":%.2f,\"body\":%.2f,\"head\":%.2f,\"xRot\":%.2f,\"vel\":%s,\"ground\":%b,"
                                        + "\"target\":%b,\"aggressive\":%b,\"swing\":%d,\"hurt\":%d,\"hp\":%.2f,\"goals\":%s,\"targets\":%s",
                                vec(m.position()), m.getYRot(), m.yBodyRot, m.getYHeadRot(), m.getXRot(), vec(m.getDeltaMovement()), m.onGround(),
                                m.getTarget() != null, m.isAggressive(), m.isSwinging() ? Math.round(m.getSwingAnimation(0) * 1000) : -1, m.hurtTime, m.getHealth(), goals(m, "goalSelector"), goals(m, "targetSelector")));
                        for (String f : extra) {
                            Object v = field(m, f);
                            mb.append(",\"").append(f).append("\":").append(v instanceof Number || v instanceof Boolean ? v.toString() : "\"" + v + "\"");
                        }
                        mb.append("}");
                    } else mb.append("null");
                    List<String> fresh = new ArrayList<>();
                    for (Entity e : level.getAllEntities()) {
                        if (e == null || e == m || e == pl || !known.add(e.getUUID())) continue;
                        fresh.add(String.format(Locale.ROOT, "{\"type\":\"%s\",\"pos\":%s,\"vel\":%s}",
                                net.minecraft.core.registries.BuiltInRegistries.ENTITY_TYPE.getKey(e.getType()).getPath(), vec(e.position()), vec(e.getDeltaMovement())));
                    }
                    line.append(String.format(Locale.ROOT, "{\"t\":%d,\"mob\":%s,\"player\":{\"pos\":%s,\"hp\":%.2f,\"vel\":%s},\"new\":[%s]}",
                            tick, mb, vec(pl.position()), hp, vec(knock), String.join(",", fresh)));
                });
                w.write(line.toString());
                w.newLine();
                // one record per server tick: wait for the next tick
                int now = server.getTickCount();
                while (server.getTickCount() == now) Thread.sleep(1);
            }
        }
        System.out.println("reflab: wrote " + file);
    }
}
