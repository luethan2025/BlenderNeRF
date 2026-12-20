import json
import os
import shutil
import random
import math
import mathutils
import subprocess
import tempfile
import time
import bpy
from bpy.app.handlers import persistent


# global addon script variables
EMPTY_NAME = 'BlenderNeRF Sphere'
CAMERA_NAME = 'BlenderNeRF Camera'
BRIGHTNESS_MATERIAL_STATE = {}
BRIGHTNESS_SCENE_STATE = {}
RENDER_PROGRESS_STATE = {}
VIDEO_ENCODERS = {}

## property poll and update functions

# camera pointer property poll function
def poll_is_camera(self, obj):
    return obj.type == 'CAMERA'

def visualize_sphere(self, context):
    scene = context.scene

    if EMPTY_NAME not in scene.objects.keys() and not scene.sphere_exists:
        # if empty sphere does not exist, create
        bpy.ops.object.empty_add(type='SPHERE') # non default location, rotation and scale here are sometimes not applied, so we enforce them manually below
        empty = context.active_object
        empty.name = EMPTY_NAME
        empty.location = scene.sphere_location
        empty.rotation_euler = scene.sphere_rotation
        empty.scale = scene.sphere_scale
        empty.empty_display_size = scene.sphere_radius

        scene.sphere_exists = True

    elif EMPTY_NAME in scene.objects.keys() and scene.sphere_exists:
        if CAMERA_NAME in scene.objects.keys() and scene.camera_exists:
            delete_camera(scene, CAMERA_NAME)

        objects = bpy.data.objects
        objects.remove(objects[EMPTY_NAME], do_unlink=True)

        scene.sphere_exists = False

def visualize_camera(self, context):
    scene = context.scene

    if CAMERA_NAME not in scene.objects.keys() and not scene.camera_exists:
        if EMPTY_NAME not in scene.objects.keys():
            scene.show_sphere = True

        bpy.ops.object.camera_add()
        camera = context.active_object
        camera.name = CAMERA_NAME
        camera.data.name = CAMERA_NAME
        camera.location = sample_from_sphere(scene)
        bpy.data.cameras[CAMERA_NAME].lens = scene.focal

        cam_constraint = camera.constraints.new(type='TRACK_TO')
        cam_constraint.track_axis = 'TRACK_Z' if scene.outwards else 'TRACK_NEGATIVE_Z'
        cam_constraint.up_axis = 'UP_Y'
        cam_constraint.target = bpy.data.objects[EMPTY_NAME]

        scene.camera_exists = True

    elif CAMERA_NAME in scene.objects.keys() and scene.camera_exists:
        objects = bpy.data.objects
        objects.remove(objects[CAMERA_NAME], do_unlink=True)

        for block in bpy.data.cameras:
            if CAMERA_NAME in block.name:
                bpy.data.cameras.remove(block)

        scene.camera_exists = False

def delete_camera(scene, name):
    objects = bpy.data.objects
    objects.remove(objects[name], do_unlink=True)

    scene.show_camera = False
    scene.camera_exists = False

    for block in bpy.data.cameras:
        if name in block.name:
            bpy.data.cameras.remove(block)

# center crop using render border for COS output
def set_center_crop(scene, crop_size=800):
    scale = scene.render.resolution_percentage / 100
    width = scene.render.resolution_x * scale
    height = scene.render.resolution_y * scale

    if width < crop_size or height < crop_size:
        return False

    scene.init_use_border = scene.render.use_border
    scene.init_use_crop_to_border = scene.render.use_crop_to_border
    scene.init_border_min_x = scene.render.border_min_x
    scene.init_border_max_x = scene.render.border_max_x
    scene.init_border_min_y = scene.render.border_min_y
    scene.init_border_max_y = scene.render.border_max_y

    scene.render.use_border = True
    scene.render.use_crop_to_border = True
    scene.render.border_min_x = 0.5 - (crop_size / width) / 2
    scene.render.border_max_x = 0.5 + (crop_size / width) / 2
    scene.render.border_min_y = 0.5 - (crop_size / height) / 2
    scene.render.border_max_y = 0.5 + (crop_size / height) / 2

    return True


def restore_center_crop(scene):
    scene.render.use_border = scene.init_use_border
    scene.render.use_crop_to_border = scene.init_use_crop_to_border
    scene.render.border_min_x = scene.init_border_min_x
    scene.render.border_max_x = scene.init_border_max_x
    scene.render.border_min_y = scene.init_border_min_y
    scene.render.border_max_y = scene.init_border_max_y

# NeRF-style spiral sampling or non-uniform random sampling
def sample_from_sphere(scene):
    if scene.cos_use_spiral:
        # NeRF-style spiral trajectory around the object
        # Camera orbits around center with optional vertical variation
        
        # Calculate frame-based angle (linear progression through spiral)
        frame_index = scene.frame_current - scene.frame_start
        total_frames = scene.cos_nb_frames
        
        # Ensure we don't divide by zero
        if total_frames <= 1:
            progress = 0.0
        else:
            progress = frame_index / (total_frames - 1)
        
        # Angle progresses linearly through spiral rotations
        theta = progress * 2 * math.pi * scene.cos_spiral_rotations
        
        # Vertical component: base elevation angle + spiral elevation adjustment
        # Start from upper_views constraint: if upper_views is True, phi stays in upper hemisphere
        base_elevation = math.pi / 4.0  # 45 degrees elevation by default
        
        if scene.cos_spiral_up_var > 0:
            # Add sinusoidal height variation
            height_variation = math.sin(progress * 2 * math.pi) * scene.cos_spiral_up_var * (math.pi / 6.0)
            phi = base_elevation + height_variation - scene.cos_spiral_elevation
        else:
            phi = base_elevation - scene.cos_spiral_elevation
        
        phi = max(0.0, min(phi, math.pi))

        # Constrain to upper hemisphere if needed
        if scene.upper_views:
            phi = max(0.0, min(phi, math.pi / 2.0))  # Clamp to [0, π/2]
        
        # Sample from sphere using spherical coordinates
        unit_x = math.cos(theta) * math.sin(phi)
        unit_y = math.sin(theta) * math.sin(phi)
        unit_z = math.cos(phi)
        unit = mathutils.Vector((unit_x, unit_y, unit_z))
    else:
        # Original random sphere sampling
        seed = (2654435761 * (scene.seed + 1)) ^ (805459861 * (scene.frame_current + 1))
        rng = random.Random(seed) # random number generator

        # sample random angles
        theta = rng.random() * 2 * math.pi
        phi = math.acos(1 - 2 * rng.random()) # ensure uniform sampling from unit sphere

        # uniform sample from unit sphere, given theta and phi
        unit_x = math.cos(theta) * math.sin(phi)
        unit_y = math.sin(theta) * math.sin(phi)
        unit_z = abs( math.cos(phi) ) if scene.upper_views else math.cos(phi)
        unit = mathutils.Vector((unit_x, unit_y, unit_z))

    # ellipsoid sample : center + rotation @ radius * unit sphere
    point = scene.sphere_radius * mathutils.Vector(scene.sphere_scale) * unit
    rotation = mathutils.Euler(scene.sphere_rotation).to_matrix()
    point = mathutils.Vector(scene.sphere_location) + rotation @ point

    return point

## two way property link between sphere and ui (property and handler functions)
# https://blender.stackexchange.com/questions/261174/2-way-property-link-or-a-filtered-property-display

def properties_ui_upd(self, context):
    can_scene_upd(self, context)

@persistent
def properties_desgraph_upd(scene):
    can_properties_upd(scene)

def properties_ui(self, context):
    scene = context.scene

    if EMPTY_NAME in scene.objects.keys():
        upd_off()
        bpy.data.objects[EMPTY_NAME].location = scene.sphere_location
        bpy.data.objects[EMPTY_NAME].rotation_euler = scene.sphere_rotation
        bpy.data.objects[EMPTY_NAME].scale = scene.sphere_scale
        bpy.data.objects[EMPTY_NAME].empty_display_size = scene.sphere_radius
        upd_on()

    if CAMERA_NAME in scene.objects.keys():
        upd_off()
        bpy.data.cameras[CAMERA_NAME].lens = scene.focal
        bpy.context.scene.objects[CAMERA_NAME].constraints['Track To'].track_axis = 'TRACK_Z' if scene.outwards else 'TRACK_NEGATIVE_Z'
        upd_on()

# if empty sphere modified outside of ui panel, edit panel properties
def properties_desgraph(scene):
    if scene.show_sphere and EMPTY_NAME in scene.objects.keys():
        upd_off()
        scene.sphere_location = bpy.data.objects[EMPTY_NAME].location
        scene.sphere_rotation = bpy.data.objects[EMPTY_NAME].rotation_euler
        scene.sphere_scale = bpy.data.objects[EMPTY_NAME].scale
        scene.sphere_radius = bpy.data.objects[EMPTY_NAME].empty_display_size
        upd_on()

    if scene.show_camera and CAMERA_NAME in scene.objects.keys():
        upd_off()
        scene.focal = bpy.data.cameras[CAMERA_NAME].lens
        scene.outwards = (bpy.context.scene.objects[CAMERA_NAME].constraints['Track To'].track_axis == 'TRACK_Z')
        upd_on()

    if EMPTY_NAME not in scene.objects.keys() and scene.sphere_exists:
        if CAMERA_NAME in scene.objects.keys() and scene.camera_exists:
            delete_camera(scene, CAMERA_NAME)

        scene.show_sphere = False
        scene.sphere_exists = False

    if CAMERA_NAME not in scene.objects.keys() and scene.camera_exists:
        scene.show_camera = False
        scene.camera_exists = False

        for block in bpy.data.cameras:
            if CAMERA_NAME in block.name:
                bpy.data.cameras.remove(block)

    if CAMERA_NAME in scene.objects.keys():
        scene.objects[CAMERA_NAME].location = sample_from_sphere(scene)


def apply_cos_brightness(scene):
    global BRIGHTNESS_MATERIAL_STATE, BRIGHTNESS_SCENE_STATE
    BRIGHTNESS_MATERIAL_STATE.clear()
    BRIGHTNESS_SCENE_STATE.clear()

    brightness = getattr(scene, 'cos_brightness', 1.0)
    if brightness == 1.0 or brightness <= 0.0:
        return

    BRIGHTNESS_SCENE_STATE['exposure'] = scene.view_settings.exposure
    scene.view_settings.exposure = math.log2(brightness)

    for mat in bpy.data.materials:
        if not mat.use_nodes or mat.node_tree is None:
            continue

        entries = []
        for node in mat.node_tree.nodes:
            if node.type == 'BSDF_PRINCIPLED':
                if 'Base Color' in node.inputs and not node.inputs['Base Color'].is_linked:
                    base = node.inputs['Base Color'].default_value
                    entries.append((node.name, 'Base Color', tuple(base)))
                    node.inputs['Base Color'].default_value = (
                        base[0] * brightness,
                        base[1] * brightness,
                        base[2] * brightness,
                        base[3],
                    )
                if 'Emission Strength' in node.inputs and not node.inputs['Emission Strength'].is_linked:
                    strength = node.inputs['Emission Strength'].default_value
                    entries.append((node.name, 'Emission Strength', strength))
                    node.inputs['Emission Strength'].default_value = strength * brightness
            elif node.type == 'EMISSION':
                if 'Strength' in node.inputs and not node.inputs['Strength'].is_linked:
                    strength = node.inputs['Strength'].default_value
                    entries.append((node.name, 'Strength', strength))
                    node.inputs['Strength'].default_value = strength * brightness

        if entries:
            BRIGHTNESS_MATERIAL_STATE[mat.name] = entries


def restore_cos_brightness():
    global BRIGHTNESS_MATERIAL_STATE, BRIGHTNESS_SCENE_STATE
    for mat_name, entries in BRIGHTNESS_MATERIAL_STATE.items():
        mat = bpy.data.materials.get(mat_name)
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue

        for node_name, input_name, original_value in entries:
            node = mat.node_tree.nodes.get(node_name)
            if node is None or input_name not in node.inputs:
                continue
            node.inputs[input_name].default_value = original_value

    BRIGHTNESS_MATERIAL_STATE.clear()

    if 'exposure' in BRIGHTNESS_SCENE_STATE:
        scene = bpy.context.scene
        scene.view_settings.exposure = BRIGHTNESS_SCENE_STATE['exposure']
        BRIGHTNESS_SCENE_STATE.clear()

def set_render_background(scene):
    scene.init_render_film_transparent = scene.render.film_transparent
    scene.init_render_file_format = scene.render.image_settings.file_format
    scene.init_render_color_mode = scene.render.image_settings.color_mode
    scene.init_render_use_file_extension = scene.render.use_file_extension
    scene.init_render_ffmpeg_format = scene.render.ffmpeg.format
    scene.init_render_ffmpeg_codec = scene.render.ffmpeg.codec
    scene.init_world = scene.world
    scene.init_render_world_temp = None

    if scene.use_transparent_background:
        scene.render.film_transparent = True
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGBA'
    else:
        scene.render.film_transparent = False
        white_world = bpy.data.worlds.new('BlenderNeRF White Render World')
        white_world.use_nodes = False
        white_world.color = (1.0, 1.0, 1.0)
        scene.world = white_world
        scene.init_render_world_temp = white_world

def restore_render_background(scene):
    scene.render.film_transparent = scene.init_render_film_transparent
    scene.render.image_settings.file_format = scene.init_render_file_format
    scene.render.image_settings.color_mode = scene.init_render_color_mode
    scene.render.use_file_extension = scene.init_render_use_file_extension
    scene.render.ffmpeg.format = scene.init_render_ffmpeg_format
    scene.render.ffmpeg.codec = scene.init_render_ffmpeg_codec
    scene.world = scene.init_world
    if scene.init_render_world_temp is not None and scene.init_render_world_temp.users == 0:
        bpy.data.worlds.remove(scene.init_render_world_temp)
    scene.init_render_world_temp = None

def find_ffmpeg(executable):
    return shutil.which(os.path.expanduser(executable)) if executable else None

def _set_render_stage(scene, stage, reset_progress=True):
    state = RENDER_PROGRESS_STATE.get(scene.as_pointer())
    if state is not None:
        state['stage_started_at'] = time.monotonic()
    scene.render_stage = stage
    scene.render_elapsed = 0.0
    if reset_progress:
        scene.render_progress = 0.0

def _redraw_render_progress():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()

def _update_render_elapsed(scene):
    state = RENDER_PROGRESS_STATE.get(scene.as_pointer())
    if state is None:
        return None
    scene.render_elapsed = time.monotonic() - state['stage_started_at']
    _redraw_render_progress()
    return 0.5

def _read_encoder_frame(progress_path):
    try:
        with open(progress_path, encoding='utf-8') as progress_file:
            lines = progress_file.readlines()
    except FileNotFoundError:
        return 0

    for line in reversed(lines):
        if line.startswith('frame='):
            try:
                return max(0, int(line.partition('=')[2].strip()))
            except ValueError:
                continue
    return 0

def _read_encoder_error(error_path):
    with open(error_path, 'rb') as error_file:
        error_file.seek(0, os.SEEK_END)
        error_file.seek(max(0, error_file.tell() - 4096))
        return error_file.read().decode('utf-8', errors='replace').strip()

def _restore_render_state(scene):
    scene.frame_step = scene.init_frame_step
    scene.frame_end = scene.init_frame_end

    if scene.rendering[2]:
        restore_center_crop(scene)
        restore_cos_brightness()
        if not scene.init_camera_exists and CAMERA_NAME in scene.objects.keys():
            delete_camera(scene, CAMERA_NAME)
        if not scene.init_sphere_exists and EMPTY_NAME in scene.objects.keys():
            objects = bpy.data.objects
            objects.remove(objects[EMPTY_NAME], do_unlink=True)
            scene.show_sphere = False
            scene.sphere_exists = False

    scene.camera = scene.init_active_camera
    scene.render_queue = ''
    scene.render_current_pass = ''
    scene.render.filepath = scene.init_output_path
    restore_render_background(scene)

def _fail_video_encoding(scene, message, remove_output=True):
    state = VIDEO_ENCODERS.pop(scene.as_pointer(), None)
    if remove_output and state and os.path.exists(state['output_path']):
        try:
            os.remove(state['output_path'])
        except OSError as error:
            message = f'{message} Could not remove incomplete MP4: {error}'
    if state:
        try:
            shutil.rmtree(state['frames_directory'])
        except FileNotFoundError:
            pass
        except OSError as error:
            message = f'{message} Could not remove temporary frames: {error}'
    _restore_render_state(scene)
    scene.rendering = (False, False, False)
    scene.render_stage = 'Video encoding failed'
    scene.render_status = message
    scene.render_progress = 0.0
    RENDER_PROGRESS_STATE.pop(scene.as_pointer(), None)
    _redraw_render_progress()

def _finish_render(scene):
    dataset_names = (scene.sof_dataset_name, scene.ttc_dataset_name, scene.cos_dataset_name)
    method_dataset_name = dataset_names[list(scene.rendering).index(True)]

    _set_render_stage(scene, 'Creating dataset ZIP', reset_progress=False)
    _restore_render_state(scene)

    output_dir = bpy.path.clean_name(method_dataset_name)
    output_path = os.path.join(scene.save_path, output_dir)
    shutil.make_archive(output_path, 'zip', output_path)
    shutil.rmtree(output_path)

    scene.rendering = (False, False, False)
    scene.render_stage = 'Complete'
    scene.render_status = ''
    scene.render_progress = 100.0
    RENDER_PROGRESS_STATE.pop(scene.as_pointer(), None)
    bpy.app.timers.register(close_render_window, first_interval=0.1)

def _start_video_encoder(scene, render_pass):
    output_path = os.path.join(render_pass['directory'], 'animation.mp4')
    progress_path = os.path.join(render_pass['frames_directory'], 'ffmpeg-progress.txt')
    error_path = os.path.join(render_pass['frames_directory'], 'ffmpeg-error.txt')
    fps = render_pass['fps'] / render_pass['fps_base']
    image_pattern = os.path.join(render_pass['frames_directory'], 'frame_%04d.png')
    command = [
        render_pass['ffmpeg_executable'],
        '-hide_banner',
        '-loglevel', 'error',
        '-y',
        '-framerate', f'{fps:.8g}',
        '-start_number', str(render_pass['frame_start']),
        '-i', image_pattern,
        '-frames:v', str(render_pass['frame_count']),
        '-c:v', 'libx264',
        '-preset', 'medium',
        '-crf', '23',
        '-pix_fmt', 'yuv420p',
        '-progress', 'pipe:1',
        '-nostats',
        output_path,
    ]

    VIDEO_ENCODERS[scene.as_pointer()] = {
        'process': None,
        'progress_path': progress_path,
        'error_path': error_path,
        'frames_directory': render_pass['frames_directory'],
        'frame_count': render_pass['frame_count'],
        'output_path': output_path,
    }

    try:
        with open(progress_path, 'w', encoding='utf-8') as progress_file, open(error_path, 'w', encoding='utf-8') as error_file:
            process = subprocess.Popen(command, stdout=progress_file, stderr=error_file)
    except OSError as error:
        _fail_video_encoding(scene, f'Could not start FFmpeg: {error}')
        return

    VIDEO_ENCODERS[scene.as_pointer()]['process'] = process
    _set_render_stage(scene, 'Encoding animation.mp4')
    bpy.app.timers.register(lambda: _poll_video_encoder(scene), first_interval=0.25)

def _poll_video_encoder(scene):
    state = VIDEO_ENCODERS.get(scene.as_pointer())
    if state is None:
        return None

    frames_done = _read_encoder_frame(state['progress_path'])
    process = state['process']
    return_code = process.poll()
    if return_code is None:
        scene.render_progress = min(99.0, frames_done / state['frame_count'] * 100.0)
        _redraw_render_progress()
        return 0.25

    if return_code != 0:
        details = _read_encoder_error(state['error_path'])
        message = f'FFmpeg exited with code {return_code}.'
        if details:
            message = f'{message} {details}'
        _fail_video_encoding(scene, message)
        return None

    scene.render_progress = 100.0
    try:
        shutil.rmtree(state['frames_directory'])
    except OSError as error:
        _fail_video_encoding(
            scene,
            f'Could not remove temporary video frames: {error}',
            remove_output=False
        )
        return None
    VIDEO_ENCODERS.pop(scene.as_pointer(), None)
    _finish_render(scene)
    return None

def start_next_render(scene):
    render_queue = json.loads(scene.render_queue)
    if not render_queue:
        return

    render_pass = render_queue.pop(0)
    scene.render_queue = json.dumps(render_queue) if render_queue else ''
    os.makedirs(render_pass['directory'], exist_ok=True)
    if render_pass.get('video'):
        render_pass['frames_directory'] = tempfile.mkdtemp(prefix='blendernerf-animation-')
    scene.render_current_pass = json.dumps(render_pass)
    scene.camera = scene.objects[render_pass['camera']]
    scene.frame_step = render_pass['frame_step']
    scene.frame_end = render_pass['frame_end']
    if render_pass.get('video'):
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGB'
        scene.render.use_file_extension = True
        scene.render.film_transparent = False
        scene.render.filepath = os.path.join(render_pass['frames_directory'], 'frame_')
        _set_render_stage(scene, 'Rendering animation frames')
    else:
        scene.render.filepath = os.path.join(render_pass['directory'], '')
        _set_render_stage(scene, 'Rendering dataset images')
    bpy.ops.render.render('INVOKE_DEFAULT', animation=True, write_still=True)

def start_render_queue(scene, render_queue):
    scene.render_queue = json.dumps(render_queue)
    scene.render_current_pass = ''
    scene.render_status = ''
    scene.render_progress = 0.0
    RENDER_PROGRESS_STATE[scene.as_pointer()] = {'stage_started_at': time.monotonic()}
    bpy.app.timers.register(lambda: _update_render_elapsed(scene), first_interval=0.5)
    start_next_render(scene)

def empty_fn(self, context): pass

can_scene_upd = properties_ui
can_properties_upd = properties_desgraph

def upd_off():  # make sub function to an empty function
    global can_scene_upd, can_properties_upd
    can_scene_upd = empty_fn
    can_properties_upd = empty_fn
def upd_on():
    global can_scene_upd, can_properties_upd
    can_scene_upd = properties_ui
    can_properties_upd = properties_desgraph


## blender handler functions

def close_render_window():
    if bpy.ops.render.view_cancel.poll():
        bpy.ops.render.view_cancel()

# reset properties back to intial
@persistent
def post_render(scene):
    if any(scene.rendering): # execute this function only when rendering with addon
        if scene.render_queue:
            bpy.app.timers.register(lambda: start_next_render(scene), first_interval=0.1)
            return

        current_pass = json.loads(scene.render_current_pass) if scene.render_current_pass else {}
        scene.render_current_pass = ''
        if current_pass.get('video'):
            _start_video_encoder(scene, current_pass)
            return

        _finish_render(scene)

@persistent
def cancel_render(scene):
    if any(scene.rendering):
        if scene.render_current_pass:
            current_pass = json.loads(scene.render_current_pass)
            frames_directory = current_pass.get('frames_directory')
            if frames_directory and os.path.isdir(frames_directory):
                shutil.rmtree(frames_directory)
        RENDER_PROGRESS_STATE.pop(scene.as_pointer(), None)
        scene.render_queue = ''
        scene.render_current_pass = ''
        post_render(scene)

# set initial property values (bpy.data and bpy.context require a loaded scene)
@persistent
def set_init_props(scene):
    filepath = bpy.data.filepath
    filename = bpy.path.basename(filepath)
    default_save_path = filepath[:-len(filename)] # remove file name from blender file path = directoy path

    scene.save_path = default_save_path
    scene.init_frame_step = scene.frame_step
    scene.init_output_path = scene.render.filepath

    bpy.app.handlers.depsgraph_update_post.remove(set_init_props)

# update cos camera when changing frame
@persistent
def cos_camera_update(scene):
    if CAMERA_NAME in scene.objects.keys():
        scene.objects[CAMERA_NAME].location = sample_from_sphere(scene)