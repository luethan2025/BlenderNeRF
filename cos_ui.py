import bpy


# camera on sphere ui class
class COS_UI(bpy.types.Panel):
    '''Camera on Sphere UI'''
    bl_idname = 'VIEW3D_PT_cos_ui'
    bl_label = 'Camera on Sphere COS'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'BlenderNeRF'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        layout.alignment = 'CENTER'

        layout.use_property_split = True
        layout.prop(scene, 'camera', text='Camera')
        layout.prop(scene, 'sphere_location')
        layout.prop(scene, 'sphere_rotation')
        layout.prop(scene, 'sphere_scale')
        layout.prop(scene, 'sphere_radius')
        layout.prop(scene, 'focal')
        
        layout.separator()
        layout.label(text='Sampling Method')
        layout.prop(scene, 'cos_use_spiral', toggle=True)
        
        if scene.cos_use_spiral:
            layout.prop(scene, 'cos_nb_frames')
            layout.prop(scene, 'cos_spiral_rotations')
            layout.prop(scene, 'cos_spiral_up_var')
            layout.prop(scene, 'cos_spiral_elevation')
            layout.prop(scene, 'upper_views', toggle=True)
            if scene.train_data:
                layout.prop(scene, 'ffmpeg_executable')
        else:
            layout.prop(scene, 'seed')
            layout.prop(scene, 'cos_nb_frames')
            layout.prop(scene, 'upper_views', toggle=True)
        
        layout.prop(scene, 'outwards', toggle=True)
        layout.prop(scene, 'cos_brightness')

        layout.use_property_split = False
        layout.separator()
        layout.label(text='Preview')

        row = layout.row(align=True)
        row.prop(scene, 'show_sphere', toggle=True)
        row.prop(scene, 'show_camera', toggle=True, text='Train Camera')

        layout.separator()
        layout.use_property_split = True
        layout.prop(scene, 'cos_dataset_name')

        layout.separator()
        layout.operator('object.camera_on_sphere', text='PLAY COS')